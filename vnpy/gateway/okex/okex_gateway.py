"""
"""

import hashlib
import hmac
import sys
import time
import json
import base64
import zlib
from copy import copy
from datetime import datetime, timedelta
from threading import Lock
from urllib.parse import urlencode
from typing import Dict

from requests import ConnectionError
from pytz import utc as UTC_TZ

from vnpy.api.rest import Request, RestClient
from vnpy.api.websocket import WebsocketClient
from vnpy.gateway.okex.object import CoinBlanceData, OkxAccountConfigData, OkxBalanceData
from vnpy.trader.constant import (
    Direction,
    Exchange,
    InstType,
    MarginMode,
    Offset,
    OrderType,
    Product,
    Side,
    Status,
    Interval
)
from vnpy.trader.gateway import BaseGateway
from vnpy.trader.object import (
    TickData,
    OrderData,
    PositionData,
    TradeData,
    AccountData,
    ContractData,
    BarData,
    OrderRequest,
    CancelRequest,
    SubscribeRequest,
    HistoryRequest,
    AccountConfigData
)

REST_HOST = "https://www.okx.com"
REAL_WS_PUB_HOST = "wss://ws.okx.com:8443/ws/v5/public"
REAL_WS_PRIVATE_HOST = "wss://ws.okx.com:8443/ws/v5/private"
REAL_WS_BIZ_HOST = "wss://ws.okx.com:8443/ws/v5/business"
DEMO_TRADING_WS_PUB_HOST = "wss://wspap.okx.com:8443/ws/v5/public"
DEMO_TRADING_WS_PRIVATE_HOST = "wss://wspap.okx.com:8443/ws/v5/private"
DEMO_TRADING_WS_BIZ_HOST = "wss://wspap.okx.com:8443/ws/v5/business"

STATUS_OKEX2VT = {
    "ordering": Status.SUBMITTING,
    "live": Status.NOTTRADED,
    "partially_filled": Status.PARTTRADED,
    "filled": Status.ALLTRADED,
    "canceled": Status.CANCELLED,
    "cancelling": Status.CANCELLED,
    "failure": Status.REJECTED,
}

DIRECTION_VT2OKEX = {Direction.LONG: "long", Direction.SHORT: "short", Direction.NET: "net", Direction.NONE: ""}
DIRECTION_OKEX2VT = {v: k for k, v in DIRECTION_VT2OKEX.items()}

SIDE_VT2OKEX = {Side.BUY: "buy", Side.SELL: "sell"}
SIDE_OKEX2VT = {v: k for k, v in SIDE_VT2OKEX.items()}

INSTTYPE_VT2OKEX = {InstType.SPOT: "spot", InstType.MARGIN: "margin", InstType.FUTURES: "futures", InstType.SWAP: "swap", InstType.OPTION: "option", InstType.ANY: "any"}
INSTTYPE_OKEX2VT = {v: k for k, v in INSTTYPE_VT2OKEX.items()}

ORDERTYPE_VT2OKEX = {
    OrderType.LIMIT: "limit",
    OrderType.MARKET: "market"
}
ORDERTYPE_OKEX2VT = {v: k for k, v in ORDERTYPE_VT2OKEX.items()}

TDMODE_VT2OKEX = {MarginMode.CROSS: "cross", MarginMode.ISOLATED: "isolated"}
TDMODE_OKEX2VT = {v: k for k, v in TDMODE_VT2OKEX.items()}

OFFSET_VT2OKEX = {Offset.OPEN: "buy", Offset.CLOSE: "sell"}
OFFSET_OKEX2VT = {v: k for k, v in OFFSET_VT2OKEX.items()}

INTERVAL_VT2OKEX = {
    Interval.MINUTE: "1m",
    Interval.MINUTES3: "3m",
    Interval.MINUTES5: "5m",
    Interval.MINUTES15: "15m",
    Interval.MINUTES30: "30m",
    Interval.HOUR: "1H",
    Interval.DAILY: "24H",
}

TIMEDELTA_MAP = {
    Interval.MINUTE: timedelta(minutes=1),
    Interval.MINUTES3: timedelta(minutes=3),
    Interval.MINUTES5: timedelta(minutes=5),
    Interval.MINUTES15: timedelta(minutes=15),
    Interval.MINUTES30: timedelta(minutes=30),
    Interval.HOUR: timedelta(hours=1),
    Interval.DAILY: timedelta(days=1),
}

class OkexGateway(BaseGateway):
    """
    VN Trader Gateway for OKEX connection.
    """

    default_setting = {
        "accountId": "",
        "API Key": "",
        "Secret Key": "",
        "Passphrase": "",
        "会话数": 3,
        "代理地址": "",
        "代理端口": "",
        "模拟盘标识": 1,
    }

    accountId = ""
    instruments = set()
    currencies = set()

    exchanges = [Exchange.OKEX]

    def __init__(self, event_engine):
        """Constructor"""
        super(OkexGateway, self).__init__(event_engine, "OKEX")

        self.rest_api = OkexRestApi(self)
        self.ws_api = OkexWebsocketApi(self)
        self.pub_api = OkexWebsocketPublicApi(self)
        self.biz_api = OkexWebsocketBizApi(self)

        self.orders = {}

    def connect(self, setting: dict):
        """"""
        self.accountId = setting["accountId"]
        key = setting["API Key"]
        secret = setting["Secret Key"]
        passphrase = setting["Passphrase"]
        session_number = setting["会话数"]
        proxy_host = setting["代理地址"]
        proxy_port = setting["代理端口"]
        flag = setting["模拟盘标识"]

        if proxy_port.isdigit():
            proxy_port = int(proxy_port)
        else:
            proxy_port = 0

        self.rest_api.connect(key, secret, passphrase,
                              session_number, proxy_host, proxy_port)

        if flag == "0":
            bizHost = REAL_WS_BIZ_HOST
            pubHost = REAL_WS_PUB_HOST
            priHost = REAL_WS_PRIVATE_HOST
        else:
            bizHost = DEMO_TRADING_WS_BIZ_HOST
            pubHost = DEMO_TRADING_WS_PUB_HOST
            priHost = DEMO_TRADING_WS_PRIVATE_HOST

        self.ws_api.connect(key, secret, passphrase, priHost, proxy_host, proxy_port)
        self.pub_api.connect(key, secret, passphrase, pubHost, proxy_host, proxy_port)
        self.biz_api.connect(key, secret, passphrase, bizHost, proxy_host, proxy_port)

    def subscribe(self, req: SubscribeRequest):
        """"""
        self.ws_api.subscribe(req)
        self.pub_api.subscribe(req)
        self.biz_api.subscribe(req)

    def send_order(self, req: OrderRequest):
        """"""
        req.accountId = self.accountId
        return self.rest_api.send_order(req)

    def cancel_order(self, req: CancelRequest):
        """"""
        req.accountId = self.accountId
        self.rest_api.cancel_order(req)

    def query_account(self):
        """"""
        pass

    def query_position(self):
        """"""
        return self.rest_api.query_position(self)

    def query_history(self, req: HistoryRequest):
        """"""
        return self.rest_api.query_history(req)

    def close(self):
        """"""
        self.rest_api.stop()
        self.ws_api.stop()
        self.pub_api.stop()
        self.biz_api.stop()

    def on_order(self, order: OrderData):
        """"""
        self.orders[order.orderid] = order
        super().on_order(order)

    def get_order(self, orderid: str):
        """"""
        return self.orders.get(orderid, None)


class OkexRestApi(RestClient):
    """
    OKEX REST API
    """

    def __init__(self, gateway: BaseGateway):
        """"""
        super(OkexRestApi, self).__init__()

        self.gateway = gateway
        self.gateway_name = gateway.gateway_name

        self.key = ""
        self.secret = ""
        self.passphrase = ""

        self.order_count = 10000
        self.order_count_lock = Lock()

        self.connect_time = 0
        self.flag = "1"

    def sign(self, request):
        """
        Generate OKEX signature.
        """
        # Sign
        # timestamp = str(time.time())
        timestamp = get_timestamp()
        request.data = json.dumps(request.data)

        if request.params:
            path = request.path + '?' + urlencode(request.params)
        else:
            path = request.path

        msg = timestamp + request.method + path + request.data
        signature = generate_signature(msg, self.secret)

        # Add headers
        request.headers = {
            'OK-ACCESS-KEY': self.key,
            'OK-ACCESS-SIGN': signature,
            'OK-ACCESS-TIMESTAMP': timestamp,
            'OK-ACCESS-PASSPHRASE': self.passphrase,
            'x-simulated-trading': self.flag,
            'Content-Type': 'application/json'
        }
        return request

    def connect(
        self,
        key: str,
        secret: str,
        passphrase: str,
        session_number: int,
        proxy_host: str,
        proxy_port: int,
    ):
        """
        Initialize connection to REST server.
        """
        self.key = key
        self.secret = secret.encode()
        self.passphrase = passphrase

        self.connect_time = int(datetime.now(UTC_TZ).strftime("%y%m%d%H%M%S"))

        self.init(REST_HOST, proxy_host, proxy_port)
        self.start(session_number)
        self.gateway.write_log("REST API启动成功")

        self.query_time()
        self.query_contract(InstType.SWAP)
        self.query_contract(InstType.MARGIN)
        self.query_account()
        self.query_balance()
        self.query_order()
        self.query_position()

    def _new_order_id(self):
        with self.order_count_lock:
            self.order_count += 1
            return self.order_count

    def send_order(self, req: OrderRequest):
        """"""
        orderid = f"a{self.connect_time}{self._new_order_id()}"

        data = {
            "clOrdId": orderid,
            "ordType": ORDERTYPE_VT2OKEX[req.type],
            "posSide": DIRECTION_VT2OKEX[req.direction],
            "side": SIDE_VT2OKEX[req.side],
            "tdMode": TDMODE_VT2OKEX[req.tdMode],
            "sz": req.volume,
            "px": req.price,
            "instId": req.symbol
        }

        if req.type == OrderType.MARKET:
            if req.direction == Direction.LONG:
                data["notional"] = req.volume
            else:
                data["size"] = req.volume
        else:
            data["price"] = req.price
            data["size"] = req.volume

        order = req.create_order_data(orderid, self.accountId, self.gateway_name)

        self.add_request(
            "POST",
            "/api/v5/trade/order",
            callback=self.on_send_order,
            data=data,
            extra=order,
            on_failed=self.on_send_order_failed,
            on_error=self.on_send_order_error,
        )

        self.gateway.on_order(order)
        return order.vt_orderid

    def cancel_order(self, req: CancelRequest):
        """"""
        data = {
            "instrument_id": req.symbol,
            "client_oid": req.orderid
        }

        path = "/api/v5/trade/cancel-order" + req.orderid
        self.add_request(
            "POST",
            path,
            callback=self.on_cancel_order,
            data=data,
            on_error=self.on_cancel_order_error,
            on_failed=self.on_cancel_order_failed,
            extra=req
        )

    def query_contract(self, instType: InstType):
        """"""
        params = {
            "instType": instType.name
        }

        self.add_request(
            "GET",
            "/api/v5/public/instruments",
            params = params,
            callback=self.on_query_contract
        )

    def query_account(self):
        """"""
        self.add_request(
            "GET",
            "/api/v5/account/config",
            callback=self.on_query_account
        )

    def query_balance(self):
        """"""
        self.add_request(
            "GET",
            "/api/v5/account/balance",
            callback=self.on_query_balance
        )

    def query_order(self):
        """"""
        self.add_request(
            "GET",
            "/api/v5/trade/orders-pending",
            callback=self.on_query_order
        )

    def query_time(self):
        """"""
        self.add_request(
            "GET",
            "/api/v5/public/time",
            callback=self.on_query_time
        )

    def query_position(self):
        self.add_request(
            "GET",
            "/api/v5/account/positions",
            callback=self.on_query_position
        )

    def on_query_contract(self, data, request):
        """"""
        for instrument_data in data["data"]:
            symbol = instrument_data["instId"]
            if symbol == 'TESTING-USDT-SWAP':
                continue
            contract = ContractData(
                symbol=symbol,
                exchange=Exchange.OKEX,
                name=symbol,
                product=Product[instrument_data["instType"]],
                size=1,
                pricetick=float('0' if instrument_data["lotSz"] == '' else instrument_data["lotSz"]),
                min_volume=float('0' if instrument_data["minSz"] == '' else instrument_data["minSz"]),
                history_data=True,
                net_position=True,
                gateway_name=self.gateway_name
            )
            self.gateway.on_contract(contract)

            self.instruments.add(instrument_data["instId"])

        self.gateway.write_log(f"合约:{symbol} 信息查询成功")

        # Start websocket api after instruments data collected
        self.gateway.ws_api.start()
        self.gateway.biz_api.start()
        self.gateway.pub_api.start()

    def on_query_account(self, data, request):
        """"""
        for account_data in data["data"]:
            account = OkxAccountConfigData(
                accountId=account_data["uid"],
                mainUid=account_data["mainUid"],
                acctLv=account_data["acctLv"],
                posMode=account_data["posMode"],
                liquidationGear=account_data["liquidationGear"],
                gateway_name='okx'
            )
            self.accounts.add(account)
            self.gateway.on_account_config(account)

        self.gateway.write_log("账户配置查询成功")

    def on_query_balance(self, data, request):
        """"""
        for account_data in data["data"]:
            account = OkxBalanceData(
                equity=account_data["adjEq"],
                mgnRatio=account_data["mgnRatio"],
                mmr=account_data["mmr"],
                balance=account_data["totalEq"],
                cashBal=0,
                gateway_name='okx',
                accountid='account',
                frozen=0,
                profit=0,
                profitRate=0
            )
            self.gateway.on_account(account)

            for detail in account_data["details"]:
                coinDetail = CoinBlanceData(
                    balance=detail["availBal"],
                    availEq=detail["availEq"],
                    cashBal=detail["cashBal"],
                    ccy=detail["ccy"],
                    equity=detail["eq"],
                    frozen=detail["frozenBal"],
                    mgnRatio=detail["mgnRatio"],
                    mmr=detail["mmr"],
                    upl=detail["upl"],
                    gateway_name='okx',
                    accountid=detail["ccy"],
                    profit=detail['totalPnl'],
                    profitRate=detail['totalPnlRatio']
                )
                self.currencies.add(coinDetail.ccy)
                self.gateway.on_account(coinDetail)

        self.gateway.write_log("账户资金查询成功")

    def on_query_order(self, data, request):
        """"""
        if data:
            for order_data in data["data"]:
                order = OrderData(
                    symbol=order_data["instId"],
                    accountId=self.accountId,
                    clientOid=order_data["clOrdId"],
                    exchange=Exchange.OKEX,
                    type=ORDERTYPE_OKEX2VT[order_data["ordType"]],
                    orderid=order_data["ordId"],
                    direction=DIRECTION_OKEX2VT[order_data["posSide"]],
                    offset=OFFSET_OKEX2VT[order_data["side"]],
                    price=float(order_data["px"]),
                    volume=float(order_data["sz"]),
                    traded=float(order_data["fillSz"]),
                    datetime=generate_datetime(order_data["cTime"]),
                    status=STATUS_OKEX2VT[order_data["state"]],
                    tdMode=TDMODE_OKEX2VT[order_data["tdMode"]],
                    gateway_name=self.gateway_name,
                )
                self.gateway.on_order(order)

        self.gateway.write_log("委托信息查询成功")

    def on_query_position(self, data, request):
        """"""
        if data:
            for position_data in data["data"]:
                position = PositionData(
                    symbol=position_data["instId"],
                    exchange=Exchange.OKEX,
                    posId=position_data["posId"],
                    direction=DIRECTION_OKEX2VT[position_data["posSide"]],
                    price=float(position_data["avgPx"]),
                    volume=float(position_data["pos"]),
                    upl=float(position_data["upl"]),
                    pnl=float(position_data["pnl"] if position_data["pnl"] != '' else 0),
                    mmr=float(position_data["mmr"]),
                    mgnRatio=float(position_data["mgnRatio"]),
                    datetime=generate_datetime(position_data["cTime"]),
                    mgnMode=TDMODE_OKEX2VT[position_data["mgnMode"]],
                    gateway_name=self.gateway_name,
                    baseBal=float(position_data["baseBal"] if position_data["baseBal"] != '' else 0),
                    quoteBal=float(position_data["quoteBal"] if position_data["quoteBal"] != '' else 0),
                    frozen=0,
                    yd_volume=0,
                )
                self.gateway.on_position(position)
        self.gateway.write_log("持仓信息查询成功")

    def on_query_time(self, data, request):
        """"""
        server_time = data["data"][0]["ts"]
        local_time = datetime.utcnow().isoformat()
        msg = f"服务器时间：{server_time}，本机时间：{local_time}"
        self.gateway.write_log(msg)

    def on_send_order_failed(self, status_code: str, request: Request):
        """
        Callback when sending order failed on server.
        """
        order = request.extra
        order.status = Status.REJECTED
        self.gateway.on_order(order)

        msg = f"委托失败，状态码：{status_code}，信息：{request.response.text}"
        self.gateway.write_log(msg)

    def on_send_order_error(
        self, exception_type: type, exception_value: Exception, tb, request: Request
    ):
        """
        Callback when sending order caused exception.
        """
        order = request.extra
        order.status = Status.REJECTED
        self.gateway.on_order(order)

        # Record exception if not ConnectionError
        if not issubclass(exception_type, ConnectionError):
            self.on_error(exception_type, exception_value, tb, request)

    def on_send_order(self, data, request):
        """Websocket will push a new order status"""
        order = request.extra

        response = data["data"]
        for res in response:
            sCode = res["sCode"]
            sMsg = res["sMsg"]
            if sCode != '0':
                order.status = Status.REJECTED
                self.gateway.on_order(order)
                self.gateway.write_log(f"委托失败：{sMsg}")
            else:
                order.status = Status.NOTTRADED
                self.gateway.write_log(f"委托成功：{sMsg}")

    def on_cancel_order_error(
        self, exception_type: type, exception_value: Exception, tb, request: Request
    ):
        """
        Callback when cancelling order failed on server.
        """
        # Record exception if not ConnectionError
        if not issubclass(exception_type, ConnectionError):
            self.on_error(exception_type, exception_value, tb, request)

    def on_cancel_order(self, data, request):
        """Websocket will push a new order status"""
        pass

    def on_cancel_order_failed(self, status_code: int, request: Request):
        """If cancel failed, mark order status to be rejected."""
        req = request.extra
        order = self.gateway.get_order(req.orderid)
        if order:
            order.status = Status.REJECTED
            self.gateway.on_order(order)

    def on_failed(self, status_code: int, request: Request):
        """
        Callback to handle request failed.
        """
        msg = f"请求失败，状态码：{status_code}，信息：{request.response.text}"
        self.gateway.write_log(msg)

    def on_error(
        self, exception_type: type, exception_value: Exception, tb, request: Request
    ):
        """
        Callback to handler request exception.
        """
        msg = f"触发异常，状态码：{exception_type}，信息：{exception_value}"
        self.gateway.write_log(msg)

        sys.stderr.write(
            self.exception_detail(exception_type, exception_value, tb, request)
        )

    def query_history(self, req: HistoryRequest):
        """"""
        buf = {}
        start_time = int(round(datetime.timestamp(req.start) * 1000))
        end_time = int(round(datetime.timestamp(req.end) * 1000))

        path = f"/api/v5/market/history-candles"

        # Create query params
        params = {
            "bar": INTERVAL_VT2OKEX[req.interval],
            "instId": req.symbol
        }

        startTime = start_time
        endTime = startTime + (TIMEDELTA_MAP[req.interval]).seconds * 100 * 1000
        while endTime < end_time:

            params["before"] = startTime
            params["after"] = endTime

            # Get response from server
            resp = self.request(
                "GET",
                path,
                params=params
            )

            # Break if request failed with other status code
            if resp.status_code // 100 != 2:
                msg = f"获取历史数据失败，状态码：{resp.status_code}，信息：{resp.text}"
                self.gateway.write_log(msg)
                break
            else:
                text = resp.json()
                if not text:
                    msg = f"获取历史数据为空"
                    break

                data = text['data']
                for l in data:
                    ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm = l
                    dt = generate_datetime(ts)
                    bar = BarData(
                        symbol=req.symbol,
                        exchange=req.exchange,
                        datetime=dt,
                        interval=req.interval,
                        volume=float(vol),
                        volCcy=float(volCcy),
                        volCcyQuote=float(volCcyQuote),
                        open_price=float(o),
                        high_price=float(h),
                        low_price=float(l),
                        close_price=float(c),
                        gateway_name=self.gateway_name
                    )
                    buf[bar.datetime] = bar

                begin = data[-1][0]
                end = data[0][0]
                msg = f"获取历史数据成功，{req.symbol} - {req.interval.value}，{begin} - {end}"
                self.gateway.write_log(msg)
                sys.stdout.write('\n' + msg)

                # Update start time
                startTime = int(end)
                endTime = int(end) + (TIMEDELTA_MAP[req.interval]).seconds * 100 * 1000

        index = list(buf.keys())
        index.sort()

        history = [buf[i] for i in index]
        return history


class OkexWebsocketApi(WebsocketClient):
    """"""

    def __init__(self, gateway):
        """"""
        super(OkexWebsocketApi, self).__init__()
        self.ping_interval = 20     # OKEX use 30 seconds for ping

        self.gateway = gateway
        self.gateway_name = gateway.gateway_name

        self.key = ""
        self.secret = ""
        self.passphrase = ""

        self.trade_count = 10000
        self.connect_time = 0

        self.callbacks = {}
        self.ticks = {}
        self.subscribed: Dict[str, SubscribeRequest] = {}

    def connect(
        self,
        key: str,
        secret: str,
        passphrase: str,
        host: str,
        proxy_host: str,
        proxy_port: int
    ):
        """"""
        self.key = key
        self.secret = secret.encode()
        self.passphrase = passphrase

        self.connect_time = int(datetime.now(UTC_TZ).strftime("%y%m%d%H%M%S"))

        self.init(host, proxy_host, proxy_port)
        # self.start()

    def unpack_data(self, data):
        """"""
        # return json.loads(zlib.decompress(data, -zlib.MAX_WBITS))
        return json.loads(data)

    def subscribe(self, req: SubscribeRequest):
        """
        Subscribe to tick data upate.
        """
        instType = INSTTYPE_VT2OKEX[req.instType]
        channel_order = {"channel":"orders", "instType":f"{instType}", "instId":f"{req.symbol}"}

        self.callbacks["order"] = self.on_order

        req = {
            "op": "subscribe",
            "args": [channel_order]
        }
        self.send_packet(req)

    def on_connected(self):
        """"""
        self.gateway.write_log("Websocket API连接成功")
        self.login()

    def on_disconnected(self):
        """"""
        self.gateway.write_log("Websocket API连接断开")

    def on_packet(self, packet: dict):
        """"""
        if "event" in packet:
            event = packet["event"]
            if event == "subscribe":
                return
            elif event == "error":
                msg = packet["msg"]
                code = packet["code"]
                self.gateway.write_log(f"Websocket API请求异常：{msg}, code:{code}")
            elif event == "login":
                self.on_login(packet)
        else:
            channel = packet["arg"]['channel']
            data = packet["data"]
            callback = self.callbacks.get(channel, None)

            if callback:
                for d in data:
                    if "details" in d:
                        for dt in d['details']:
                            callback(dt)
                    else:
                       callback(d)

    def on_error(self, exception_type: type, exception_value: Exception, tb):
        """"""
        msg = f"触发异常，状态码：{exception_type}，信息：{exception_value}"
        self.gateway.write_log(msg)

        sys.stderr.write(self.exception_detail(
            exception_type, exception_value, tb))

    def login(self):
        """
        Need to login befores subscribe to websocket topic.
        """
        timestamp = str(time.time())

        msg = timestamp + 'GET' + '/users/self/verify'
        signature = generate_signature(msg, self.secret)

        req = {
            "op": "login",
            "args": [{
                "apiKey": self.key,
                "passphrase": self.passphrase,
                "timestamp": timestamp,
                "sign": signature.decode("utf-8")
            }]
        }
        self.send_packet(req)
        self.callbacks['login'] = self.on_login

    def subscribe_topic(self):
        """
        Subscribe to all private topics.
        """
        self.callbacks["account"] = self.on_account

        # Subscribe to account update
        channels = []
        for currency in self.currencies:
            channel = {
                "channel": "account",
                "ccy" : f"{currency}"
            }
            channels.append(channel)

        req = {
            "op": "subscribe",
            "args": channels
        }
        self.send_packet(req)

    def on_login(self, data: dict):
        """"""
        success = data["code"]

        if success == '0':
            self.gateway.write_log("Websocket API登录成功")
            self.subscribe_topic()

            for req in list(self.subscribed.values()):
                self.subscribe(req)
        else:
            self.gateway.write_log("Websocket API登录失败")

    def on_ticker(self, d):
        """"""
        symbol = d['instId']
        tick = self.ticks.get(symbol, None)
        if not tick:
            return

        tick.last_price = float(d["last"])
        tick.open_price = float(d["open24h"])
        tick.high_price = float(d["high24h"])
        tick.low_price = float(d["low24h"])
        tick.volume = float(d["volCcy24h"])
        tick.bid_price_1 = float(d["bidPx"])
        tick.bid_volume_1 = float(d["bidSz"])
        tick.ask_price_1 = float(d["askPx"])
        tick.ask_volume_1 = float(d["askSz"])
        tick.datetime = generate_datetime(d["ts"])
        self.gateway.on_tick(copy(tick))

    def on_depth(self, d):
        """"""
        symbol = d["instrument_id"]
        tick = self.ticks.get(symbol, None)
        if not tick:
            return

        bids = d["bids"]
        asks = d["asks"]
        for n in range(min(5, len(bids))):
            price, volume, _ = bids[n]
            tick.__setattr__("bid_price_%s" % (n + 1), float(price))
            tick.__setattr__("bid_volume_%s" % (n + 1), float(volume))

        for n in range(min(5, len(asks))):
            price, volume, _ = asks[n]
            tick.__setattr__("ask_price_%s" % (n + 1), float(price))
            tick.__setattr__("ask_volume_%s" % (n + 1), float(volume))

        tick.datetime = generate_datetime(d["timestamp"])
        self.gateway.on_tick(copy(tick))

    def on_order(self, d):
        """"""
        order = OrderData(
            symbol=d["instId"],
            orderid=d["clOrdId"],
            accountId=d["clOrdId"][d["clOrdId"].find("_")],
            exchange=Exchange.OKEX,
            type=ORDERTYPE_OKEX2VT[d["type"]],
            direction=DIRECTION_OKEX2VT[d["posDide"]],
            side=SIDE_OKEX2VT[d["side"]],
            price=float(d["price"]),
            volume=float(d["size"]),
            traded=float(d["filled_size"]),
            datetime=generate_datetime(d["timestamp"]),
            status=STATUS_OKEX2VT[d["status"]],
            gateway_name=self.gateway_name,
        )
        self.gateway.on_order(copy(order))

        trade_volume = d.get("last_fill_qty", 0)
        if not trade_volume or float(trade_volume) == 0:
            return

        self.trade_count += 1
        tradeid = f"{self.connect_time}{self.trade_count}"

        trade = TradeData(
            symbol=order.symbol,
            exchange=order.exchange,
            orderid=order.orderid,
            tradeid=tradeid,
            direction=order.direction,
            price=float(d["last_fill_px"]),
            volume=float(trade_volume),
            datetime=generate_datetime(d["last_fill_time"]),
            gateway_name=self.gateway_name
        )
        self.gateway.on_trade(trade)

    def on_account(self, detail):
        """"""
        account = CoinBlanceData(
            balance=detail["availBal"],
            availEq=detail["availEq"],
            cashBal=detail["cashBal"],
            ccy=detail["ccy"],
            equity=detail["eq"],
            frozen=detail["frozenBal"],
            mgnRatio=detail["mgnRatio"],
            mmr=detail["mmr"],
            upl=detail["upl"],
            accountid=detail["ccy"],
            profit=detail['totalPnl'],
            profitRate=detail['totalPnlRatio'],
            gateway_name=self.gateway_name
        )

        self.gateway.on_account(copy(account))

class OkexWebsocketPublicApi(OkexWebsocketApi):
    """"""
    def __init__(self, gateway):
        """"""
        super(OkexWebsocketPublicApi, self).__init__(gateway)

    def subscribe(self, req: SubscribeRequest):
        """
        Subscribe to tick data upate.
        """
        self.subscribed[req.vt_symbol] = req

        tick = TickData(
            symbol=req.symbol,
            exchange=req.exchange,
            name=req.symbol,
            datetime=datetime.now(UTC_TZ),
            gateway_name=self.gateway_name,
        )
        self.ticks[req.symbol] = tick

        channel_ticker = {"channel":"tickers", "instId":f"{req.symbol}"}
        channel_depth = {"channel":"books", "instId":f"{req.symbol}"}

        self.callbacks["tickers"] = self.on_ticker
        self.callbacks["depth5"] = self.on_depth

        req = {
            "op": "subscribe",
            "args": [channel_ticker, channel_depth]
        }
        self.send_packet(req)

    def on_connected(self):
        """"""
        self.gateway.write_log("Websocket API连接成功")
        data = {
            "code" : '0'
        }
        self.on_login(data) 

    def subscribe_topic(self):
        """
        Subscribe to all private topics.
        """
        self.callbacks["tickers"] = self.on_ticker
        self.callbacks["depth5"] = self.on_depth

        # Subscribe to order update
        channels = []
        for instrument_id in self.instruments:
            # channel = f"order:{instrument_id}"
            channel_ticker = {"channel":"tickers", "instId":f"{instrument_id}"}
            channel_depth = {"channel":"books", "instId":f"{instrument_id}"}
            channels.append(channel_ticker)
            channels.append(channel_depth)

        req = {
            "op": "subscribe",
            "args": channels
        }
        self.send_packet(req)

class OkexWebsocketBizApi(OkexWebsocketApi):
    """"""
    def __init__(self, gateway):
        """"""
        super(OkexWebsocketBizApi, self).__init__(gateway)

    def subscribe_topic(self):
        """
        Subscribe to all private topics.
        """
        self.callbacks["order"] = self.on_order

        # Subscribe to order update
        channels = []
        for instrument_id in self.instruments:
            # channel = f"order:{instrument_id}"
            channel = { "channel":"sprd-orders", "sprdId":f"{instrument_id}"}
            channels.append(channel)

        req = {
            "op": "subscribe",
            "args": channels
        }
        self.send_packet(req)

        # Subscribe to BTC/USDT trade for keep connection alive
        req = {
            "op": "subscribe",
            "args": [
                {
                    "channel":"sprd-orders",
                    "sprdId":"BTC-USDT"
                }
            ]
        }
        self.send_packet(req)


def generate_signature(msg: str, secret_key: str):
    """OKEX V3 signature"""
    return base64.b64encode(hmac.new(secret_key, msg.encode(), hashlib.sha256).digest())


def get_timestamp():
    """"""
    now = datetime.utcnow()
    timestamp = now.isoformat("T", "milliseconds")
    return timestamp + "Z"


def generate_datetime(timestamp: str) -> datetime:
    """parse timestamp into local time."""
    timestr = datetime.fromtimestamp(int(timestamp) / 1000).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    dt = datetime.strptime(timestr, "%Y-%m-%dT%H:%M:%S.%fZ")
    dt = UTC_TZ.localize(dt)
    return dt
