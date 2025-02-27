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

class OkbDualMaStrategy(CtaTemplate):
    """OKB双均线趋势策略"""
    author = "AI Trader"

    fast_window = 10       # 快线周期
    slow_window = 60       # 慢线周期
    fixed_size = 1         # 单次交易数量
    trailing_percent = 0.8 # 移动止损比例（0.8%）
    atr_window = 20        # ATR周期

    parameters = ["fast_window", "slow_window", "fixed_size",
                  "trailing_percent", "atr_window"]

    variables = ["fast_ma", "slow_ma", "atr_value"]

    def __init__(self, cta_engine, strategy_name, vt_symbol, setting):
        super().__init__(cta_engine, strategy_name, vt_symbol, setting)

        self.bg = BarGenerator(self.on_bar)  # K线生成器
        self.am = ArrayManager(size=100)     # 数据容器

    def on_init(self):
        """策略初始化"""
        self.write_log("策略初始化")
        self.load_bar(30)  # 加载30天历史数据

    def on_start(self):
        """策略启动"""
        self.write_log("策略启动")

    def on_stop(self):
        """策略停止"""
        self.write_log("策略停止")

    def on_tick(self, tick: TickData):
        """Tick处理"""
        self.bg.update_tick(tick)

    def on_bar(self, bar: BarData):
        """1分钟K线处理"""
        # 更新数据
        self.am.update_bar(bar)
        if not self.am.inited:
            return

        # 计算指标
        fast_ma = self.am.sma(self.fast_window)
        slow_ma = self.am.sma(self.slow_window)
        atr_value = self.am.atr(self.atr_window)

        # 确定交叉信号
        golden_cross = (fast_ma < slow_ma) and (fast_ma > slow_ma)
        dead_cross = (fast_ma > slow_ma) and (fast_ma < slow_ma)

        # 持仓管理
        if self.pos == 0:
            # 开仓条件
            if golden_cross:
                self.buy(bar.close_price + 5, self.fixed_size)
                self.stop_loss = bar.close_price * (1 - self.trailing_percent/100)
                
            elif dead_cross:
                self.short(bar.close_price - 5, self.fixed_size)
                self.stop_loss = bar.close_price * (1 + self.trailing_percent/100)

        elif self.pos > 0:
            # 多头持仓管理
            self.stop_loss = max(self.stop_loss, 
                               bar.close_price * (1 - self.trailing_percent/100))
            if bar.close_price <= self.stop_loss:
                self.sell(bar.close_price - 5, abs(self.pos))

            # 动态止盈：当价格超过入场价2倍ATR时，设置追踪止盈
            if bar.close_price >= self.entry_price + 2*atr_value:
                self.trailing_stop = True

        elif self.pos < 0:
            # 空头持仓管理
            self.stop_loss = min(self.stop_loss,
                               bar.close_price * (1 + self.trailing_percent/100))
            if bar.close_price >= self.stop_loss:
                self.cover(bar.close_price + 5, abs(self.pos))

            # 动态止盈
            if bar.close_price <= self.entry_price - 2*atr_value:
                self.trailing_stop = True

        # 更新图形界面
        self.put_event()

    def on_order(self, order: OrderData):
        """委托回报"""
        pass

    def on_trade(self, trade: TradeData):
        """成交回报"""
        self.put_event()
