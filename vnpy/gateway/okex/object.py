from dataclasses import dataclass
from vnpy.trader.object import BaseData

@dataclass
class OkxAccountData(BaseData):
    # 美金层面权益
    balance: float
    # 美金层面有效保证金,适用于跨币种保证金模式/组合保证金模式
    equity: float
    # 美金层面维持保证金,适用于跨币种保证金模式/组合保证金模式
    mmr: float
    # 美金层面保证金率,适用于跨币种保证金模式/组合保证金模式
    mgnRatio: float
    accountid: str
    frozen: float
    profit: float
    profitRate: float
    cashBal: float

    def __post_init__(self):
        """"""
        self.available = self.balance
        self.vt_accountid = f"{self.gateway_name}.{self.accountid}"

@dataclass
class CoinBlanceData(BaseData):
    # 可用余额，适用于简单交易模式/单币种保证金模式/跨币种保证金模式/组合保证金模式
    balance: float
    # 可用保证金.适用于单币种保证金模式/跨币种保证金模式/组合保证金模式
    availEq: float
    # 币种余额
    cashBal: float
    # 币种
    ccy: str
    # 币种总权益
    equity: float
    # 保证金率，衡量账户内某项资产风险的指标,适用于单币种保证金模式
    mgnRatio: float
    mmr: float
    upl: float
    accountid: str
    # 币种占用金额
    frozen: float
    profit: float
    profitRate: float

    def __post_init__(self):
        """"""
        self.available = self.balance
        self.vt_accountid = f"{self.gateway_name}.{self.accountid}"