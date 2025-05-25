from dataclasses import dataclass
from vnpy.trader.object import AccountConfigData, AccountData, BaseData

@dataclass
class OkxBalanceData(AccountData):
    # 美金层面权益
    balance: float
    # 美金层面有效保证金,适用于跨币种保证金模式/组合保证金模式
    equity: float = 0
    # 美金层面维持保证金,适用于跨币种保证金模式/组合保证金模式
    mmr: float = 0
    # 美金层面保证金率,适用于跨币种保证金模式/组合保证金模式
    mgnRatio: float = 0
    accountid: str
    frozen: float
    profit: float = 0
    profitRate: float = 0
    cashBal: float = 0

    def __post_init__(self):
        """"""
        self.available = self.balance
        self.vt_accountid = f"{self.gateway_name}.{self.accountid}"

@dataclass
class CoinBlanceData(AccountData):
    # 可用余额，适用于简单交易模式/单币种保证金模式/跨币种保证金模式/组合保证金模式
    balance: float
    # 可用保证金.适用于单币种保证金模式/跨币种保证金模式/组合保证金模式
    availEq: float = 0
    # 币种余额
    cashBal: float = 0
    # 币种
    ccy: str = ''
    # 币种总权益
    equity: float = 0
    # 保证金率，衡量账户内某项资产风险的指标,适用于单币种保证金模式
    mgnRatio: float = 0
    mmr: float = 0
    upl: float = 0
    accountid: str
    # 币种占用金额
    frozen: float = 0
    profit: float = 0
    profitRate: float = 0

    def __post_init__(self):
        """"""
        self.available = self.balance
        self.vt_accountid = f"{self.gateway_name}.{self.accountid}"

@dataclass
class OkxAccountConfigData(AccountConfigData):
    # 当前请求的账户ID，账户uid和app上的一致
    accountId: str
    # 当前请求的母账户ID
    # 如果 uid = mainUid，代表当前账号为母账户；如果 uid != mainUid，代表当前账户为子账户。
    mainUid: str
    # 账户模式 1：现货模式 2：合约模式 3：跨币种保证金模式 4：组合保证金模式
    acctLv: str
    # 持仓方式 long_short_mode：开平仓模式 net_mode：买卖模式 仅适用交割/永续
    posMode: str
    # 强平提醒的维持保证金率水平
    # 3 和 -1 代表维持保证金率达到 300% 时，每隔 1 小时 app 和 "爆仓风险预警推送频道"会推送通知。-1 是初始值，与-3有着同样效果
    # 0 代表不提醒
    liquidationGear: str

    def __post_init__(self):
        """"""
        self.vt_accountid = f"{self.gateway_name}.{self.accountId}"