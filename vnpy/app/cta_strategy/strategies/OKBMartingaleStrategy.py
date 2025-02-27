from vnpy.app.cta_strategy import (
    CtaTemplate,
    StopOrder,
    TickData,
    BarData,
    TradeData,
    OrderData,
    BarGenerator,
    ArrayManager,
)
from vnpy.trader.constant import Interval, Direction

class OKBMartingaleStrategy(CtaTemplate):
    """OKB马丁格尔策略（带增强风控）"""
    author = "AI Trader (OKB特别版)"

    # 策略参数
    base_volume = 0.1              # 基础仓位(OKB数量)
    step_ratio = 0.03              # 加仓间隔比例(3%)
    martingale_multiple = 1.8      # 加仓倍数(建议1.5-2.5)
    max_stages = 7                 # 最大加仓层级
    profit_target = 0.025          # 止盈目标(2.5%)
    circuit_breaker = 0.2          # 熔断机制(20%总资金回撤)
    volatility_filter = 20         # 波动率过滤(ATR20)
    rsi_period = 14                # RSI过滤周期

    # 策略变量
    stage = 0                      # 当前加仓阶段
    average_price = 0.0            # 持仓均价
    position = 0.0                 # 持仓数量
    atr_value = 0.0                # 当前波动率值
    rsi_value = 50.0               # RSI值

    parameters = [
        "base_volume",
        "step_ratio",
        "martingale_multiple",
        "max_stages",
        "profit_target",
        "circuit_breaker",
        "volatility_filter",
        "rsi_period"
    ]
    
    variables = [
        "stage",
        "average_price",
        "position",
        "atr_value",
        "rsi_value"
    ]

    def __init__(self, cta_engine, strategy_name, vt_symbol, setting):
        super().__init__(cta_engine, strategy_name, vt_symbol, setting)
        
        # 原生15分钟K线直接使用，无需BarGenerator
        self.am = ArrayManager(size=100)  # 足够存储2.5天数据(100根15分钟K线)
        
        # 辅助指标计算
        self.am_rsi = ArrayManager(size=self.rsi_period*3)
        self.am_atr = ArrayManager(size=self.volatility_filter*2)

    def on_init(self):
        """策略初始化"""
        self.load_bar(3)  # 加载3天历史数据(288根15分钟K线)
        self.write_log(f"策略初始化完成，已加载{self.am.size}根历史K线")

    def on_bar(self, bar: BarData):
        """15分钟K线处理主逻辑"""
        # 更新数据容器
        self.am.update_bar(bar)
        self.am_rsi.update_bar(bar)
        self.am_atr.update_bar(bar)
        
        if not self.am.inited:
            return

        # 计算技术指标
        self.calculate_indicators(bar)
        
        # 执行交易逻辑
        self.execute_trading(bar)
        
        # 风险监控
        self.monitor_risk(bar)
        
        self.put_event()

    def calculate_indicators(self, bar: BarData):
        """计算必要技术指标"""
        # 计算ATR波动率
        if self.am_atr.inited:
            self.atr_value = self.am_atr.atr(self.volatility_filter)
        
        # 计算RSI超买超卖
        if self.am_rsi.inited and len(self.am_rsi.close_array) >= self.rsi_period:
            self.rsi_value = self.am_rsi.rsi(self.rsi_period)
        
        # 计算资金曲线
        self.equity = self.cta_engine.get_account().balance + self.position * (bar.close_price - self.average_price)

    def execute_trading(self, bar: BarData):
        """执行交易决策"""
        # 空仓时初始开仓
        if self.position == 0 and self.check_open_condition(bar):
            self.open_position(bar, self.base_volume)
            return
        
        # 持仓时管理
        if self.position > 0:
            self.manage_position(bar)

    def check_open_condition(self, bar: BarData) -> bool:
        """开仓条件检查"""
        # RSI过滤（避免超买区开仓）
        if self.rsi_value > 65:
            return False
            
        # 波动率过滤（排除低波动时段）
        if self.atr_value / bar.close_price < 0.01:  # ATR小于1%
            return False
            
        # 价格过滤（排除跳空缺口）
        if abs(bar.open_price/bar.close_price -1) > 0.03:  # 开盘收盘价差>3%
            return False
            
        return True

    def open_position(self, bar: BarData, volume: float):
        """执行开仓"""
        self.buy(bar.close_price, volume)
        self.average_price = bar.close_price
        self.position = volume
        self.stage = 1
        self.write_log(f"初始开仓 {volume}手 @ {bar.close_price}")

    def manage_position(self, bar: BarData):
        """持仓管理"""
        # 止盈检查
        if (bar.close_price - self.average_price)/self.average_price >= self.profit_target:
            self.close_position(bar)
            return
            
        # 加仓逻辑
        drawdown = (self.average_price - bar.close_price)/self.average_price
        if drawdown >= self.step_ratio * self.stage**0.5:  # 动态加仓间距
            self.add_position(bar)
            
        # 动态止盈跟踪
        self.trailing_stop(bar)

    def add_position(self, bar: BarData):
        """执行加仓"""
        if self.stage >= self.max_stages:
            return
            
        # 计算加仓量：几何级数增长
        add_vol = self.base_volume * (self.martingale_multiple ** self.stage)
        
        # 执行加仓
        self.buy(bar.close_price, add_vol)
        
        # 更新平均价格
        total_cost = self.average_price * self.position + bar.close_price * add_vol
        self.position += add_vol
        self.average_price = total_cost / self.position
        self.stage += 1
        self.write_log(f"第{self.stage}次加仓 {add_vol}手 @ {bar.close_price}")

    def trailing_stop(self, bar: BarData):
        """跟踪止盈策略"""
        # 最高价回撤止损
        if bar.high_price > self.average_price * (1 + self.profit_target):
            trail_level = bar.high_price * (1 - self.profit_target/2)
            if bar.close_price < trail_level:
                self.close_position(bar)

    def monitor_risk(self, bar: BarData):
        """风险监控"""
        # 总资金回撤熔断
        initial_balance = self.cta_engine.get_account().initial_balance
        if self.equity < initial_balance * (1 - self.circuit_breaker):
            self.close_position(bar)
            self.write_log(f"触发熔断机制，当前净值：{self.equity}")
            
        # 单日最大亏损控制
        daily_return = (self.equity - initial_balance) / initial_balance
        if daily_return < -0.1:  # 单日亏损超过10%
            self.close_position(bar)
            self.write_log(f"触发单日亏损限制，当前日收益：{daily_return:.2%}")

    def close_position(self, bar: BarData):
        """平仓操作"""
        if self.position > 0:
            self.sell(bar.close_price, abs(self.position))
            self.write_log(f"平仓 {self.position}手 @ {bar.close_price}")
            self.position = 0.0
            self.stage = 0
            self.average_price = 0.0

    def on_order(self, order: OrderData):
        """委托回报处理"""
        if order.status == Status.ALLTRADED:
            self.put_event()

    def on_trade(self, trade: TradeData):
        """成交回报处理"""
        self.put_event()

    def stop(self):
        """策略停止"""
        self.close_position()
        self.write_log("策略停止")
        self.put_event()