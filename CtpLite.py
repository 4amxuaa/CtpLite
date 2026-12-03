# -*- coding: utf-8 -*-
import ctypes, json, queue, os, sys, time, threading
from enum import IntEnum

os.chdir(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.dirname(os.path.abspath(__file__))
DLL = os.path.join(BASE, "ctp.dll")
CFG = os.path.join(BASE, "config.ini")
_CB = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_char_p, ctypes.c_int)


# ============================== 枚举 ==============================
class objtype(IntEnum):
    bar = 1
    renko = 2
    tick = 3


class cycle(IntEnum):
    Sec1 = 1; Sec3 = 3; Sec5 = 5; Sec10 = 10; Sec15 = 15; Sec30 = 30
    Min1 = 60; Min3 = 180; Min5 = 300; Min15 = 900; Min30 = 1800
    Hour1 = 3600; Day = 86400
class DataType(IntEnum):
    BAR = 1
    RENKO = 2
    TICK = 3

class KlineCycle(IntEnum):
    SEC1 = 1; SEC3 = 3; SEC5 = 5; SEC10 = 10; SEC15 = 15; SEC30 = 30
    MIN1 = 60; MIN3 = 180; MIN5 = 300; MIN15 = 900; MIN30 = 1800
    HOUR1 = 3600; DAY = 86400


class ObjType(IntEnum):        # 或 BarType / DataType / EventType
    BAR = 1
    RENKO = 2
    TICK = 3
class Cycle(IntEnum):          # 或 KlineCycle / Period / Timeframe
    SEC1 = 1; SEC3 = 3; SEC5 = 5; SEC10 = 10; SEC15 = 15; SEC30 = 30
    MIN1 = 60; MIN3 = 180; MIN5 = 300; MIN15 = 900; MIN30 = 1800
    HOUR1 = 3600; DAY = 86400


# ============================== Api ==============================
class Api:
    def __init__(self):
        self.dll = ctypes.CDLL(DLL)
        self.q = queue.Queue()
        self._pos = {}          # {(sid,symbol): {"pos_long":0,"pos_short":0}}
        self._login_args = None

        @_CB
        def _on_data(t, d, l):
            try:
                self.q.put(json.loads(d[:l].decode("gbk", errors="ignore")))
            except Exception as e:
                print("[cb] 解析失败:", e)

        self._cb = _on_data
        self.dll.SetOnDataCallback.argtypes = [_CB]
        self.dll.SetOnDataCallback.restype = None
        self.dll.SetOnDataCallback(self._cb)

        self.dll.Init.argtypes = [ctypes.c_char_p]
        if hasattr(self.dll, "InitEx"):
            self.dll.InitEx.argtypes = [ctypes.c_char_p] * 8
        self.dll.SubscribeSymbol.argtypes = [ctypes.c_char_p]
        self.dll.SubscribeKLine.argtypes = [ctypes.c_char_p, ctypes.c_int]
        if hasattr(self.dll, "SubscribeRenko"):
            self.dll.SubscribeRenko.argtypes = [ctypes.c_char_p, ctypes.c_int]
        self.dll.GetKLine.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
        self.dll.GetKLine.restype = ctypes.c_char_p
        for f in ("Buy", "Sell", "BuyClose", "SellClose"):
            getattr(self.dll, f).argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_double]

    def init(self, broker_id, user_id, password, app_id, auth_code,
             td_addr, md_addr, license_key=""):
        self._login_args = dict(broker_id=broker_id, user_id=user_id, password=password,
                                app_id=app_id, auth_code=auth_code, td_addr=td_addr,
                                md_addr=md_addr, license_key=license_key)
        return self

    def start(self):
        if self._login_args is not None:
            a = self._login_args
            if not hasattr(self.dll, "InitEx"):
                sys.exit("DLL 不支持 InitEx，请改用 config.ini")
            rc = self.dll.InitEx(a["broker_id"].encode(), a["user_id"].encode(),
                                 a["password"].encode(), a["app_id"].encode(),
                                 a["auth_code"].encode(), a["td_addr"].encode(),
                                 a["md_addr"].encode(), a["license_key"].encode())
            if rc != 0:
                sys.exit(f"InitEx 失败 rc={rc}")
        else:
            self.dll.Init(CFG.encode())
        self.dll.Start()

    def stop(self):
        self.dll.Stop(); self.dll.Cleanup()

    def sub(self, s):            self.dll.SubscribeSymbol(s.encode())
    def sub_kl(self, s, p):      self.dll.SubscribeKLine(s.encode(), int(p))
    def sub_renko(self, s, p):
        if hasattr(self.dll, "SubscribeRenko"):
            self.dll.SubscribeRenko(s.encode(), int(p))

    def kline(self, s, p, n=100):
        raw = self.dll.GetKLine(s.encode(), int(p), int(n))
        return json.loads(raw.decode("utf-8", "ignore") or "[]")

    def buy(self, s, v, p):        self.dll.Buy(s.encode(), int(v), ctypes.c_double(p))
    def sell(self, s, v, p):       self.dll.Sell(s.encode(), int(v), ctypes.c_double(p))
    def buy_close(self, s, v, p):  self.dll.BuyClose(s.encode(), int(v), ctypes.c_double(p))
    def sell_close(self, s, v, p): self.dll.SellClose(s.encode(), int(v), ctypes.c_double(p))

    # ---- 多空仓位账本 ----
    def get_pos(self, sid, symbol):
        return dict(self._pos.setdefault((sid, symbol), {"pos_long": 0, "pos_short": 0}))

    def add_pos(self, sid, symbol, dlong=0, dshort=0):
        d = self._pos.setdefault((sid, symbol), {"pos_long": 0, "pos_short": 0})
        d["pos_long"] = max(0, d["pos_long"] + dlong)
        d["pos_short"] = max(0, d["pos_short"] + dshort)

    def set(self, s, target, p, lot=1, strategy_id="default"):
        """净仓位模式（保留兼容）"""
        key = (strategy_id, s)
        cur = self._pos.get(key, {"pos_long": 0, "pos_short": 0})
        net = cur["pos_long"] - cur["pos_short"]
        if target == net:
            return net
        if net > 0: self.sell_close(s, net, p)
        elif net < 0: self.buy_close(s, -net, p)
        if target > 0: self.buy(s, target, p); self.add_pos(strategy_id, s, target, 0)
        elif target < 0: self.sell(s, -target, p); self.add_pos(strategy_id, s, 0, -target)
        return target


# ============================== CtpLite ==============================
class CtpLite:
    def __init__(self):
        self.api = Api()
        self._bar = []; self._renko = []; self._tick = []
        self._order = []; self._account = []; self._pos = []; self._poslist = []
        self._subs_all = set()
        self._strategy = "default"
        self._strategy_stack = []

    def init(self, **kw):
        self.api.init(**kw); return self

    def strategy(self, name):
        app = self
        class _Ctx:
            def __enter__(ctx):
                app._strategy_stack.append(app._strategy); app._strategy = name; return name
            def __exit__(ctx, *a):
                app._strategy = app._strategy_stack.pop()
        return _Ctx()

    def on_bar(self, symbol=None, period=None):
        sid = self._strategy
        def deco(fn):
            self._bar.append((sid, symbol, period, fn))
            if symbol: self._subs_all.add(("kl", symbol, period))
            return fn
        return deco

    def on_tick(self, symbol=None):
        sid = self._strategy
        def deco(fn):
            self._tick.append((sid, symbol, fn))
            if symbol: self._subs_all.add(("tick", symbol, None))
            return fn
        return deco

    def on_renko(self, symbol=None, ticks=5):
        sid = self._strategy
        def deco(fn):
            self._renko.append((sid, symbol, ticks, fn))
            if symbol: self._subs_all.add(("renko", symbol, ticks))
            return fn
        return deco

    def on_order(self):
        sid = self._strategy
        def deco(fn): self._order.append((sid, fn)); return fn
        return deco

    def on_pos(self, symbol=None):
        sid = self._strategy
        def deco(fn):
            self._pos.append((sid, symbol, fn))
            if symbol: self._subs_all.add(("tick", symbol, None))
            return fn
        return deco

    def on_poslist(self):
        sid = self._strategy
        def deco(fn): self._poslist.append((sid, fn)); return fn
        return deco

    def on_account(self):
        sid = self._strategy
        def deco(fn): self._account.append((sid, fn)); return fn
        return deco

    # ---- 交易 ----
    def set(self, s, target, p, lot=1, strategy=None):
        return self.api.set(s, target, p, lot, strategy or self._strategy)
    def buy(self, s, v, p):        return self.api.buy(s, v, p)
    def sell(self, s, v, p):       return self.api.sell(s, v, p)
    def buy_close(self, s, v, p):  return self.api.buy_close(s, v, p)
    def sell_close(self, s, v, p): return self.api.sell_close(s, v, p)
    def kline(self, s, p, n=100):  return self.api.kline(s, p, n)

    def run(self):
        self.api.start(); time.sleep(3)
        for kind, sym, arg in self._subs_all:
            if kind == "tick":   self.api.sub(sym)
            elif kind == "kl":   self.api.sub(sym); self.api.sub_kl(sym, arg)
            elif kind == "renko":self.api.sub(sym); self.api.sub_renko(sym, arg)
        print(f"[ctp] 策略数={len({x[0] for x in self._bar+self._tick+self._renko})}，"
              f"订阅项={len(self._subs_all)}（Ctrl+C 退出）")
        try:
            while True: self._dispatch(self.api.q.get())
        except KeyboardInterrupt:
            print("\n[ctp] 退出"); self.api.stop()

    def _dispatch(self, m):
        t = m.get("type")
        if t == 91:
            for sid, sym, per, fn in self._bar:
                if sym and m.get("symbol") != sym: continue
                if per and m.get("period") != per: continue
                m["_strategy_id"] = sid; fn(m)
        elif t == 88:
            for sid, sym, per, fn in self._renko:
                if sym and m.get("symbol") != sym: continue
                if per and m.get("brick_ticks") != per: continue
                m["_strategy_id"] = sid; fn(m)
        elif t == 31:
            for sid, sym, fn in self._tick:
                if sym and m.get("instrument_id") != sym: continue
                m["_strategy_id"] = sid; fn(m)
        elif t == 33:
            for sid, fn in self._order: m["_strategy_id"] = sid; fn(m)
        elif t == 4:
            for sid, fn in self._account: m["_strategy_id"] = sid; fn(m)
        elif t == 90:
            for sid, sym, fn in self._pos:
                if sym and m.get("symbol") != sym: continue
                m["_strategy_id"] = sid; fn(m)
        elif t == 100:
            for sid, fn in self._poslist: m["_strategy_id"] = sid; fn(m)


# ============================== Strategy 基类 ==============================
class Strategy:
    name = None
    codelist = []
    objtype = objtype.bar
    cycle = cycle.Min5
    renko_ticks = 5

    def __init__(self, app):
        self.app = app
        self.name = self.name or type(self).__name__
        self.last_tick = {}
        self.bind()

    def bind(self):
        app = self.app
        with app.strategy(self.name):
            for code in self.codelist:
                if self.objtype == objtype.bar:
                    @app.on_bar(code, int(self.cycle))
                    def _bar(m, _c=code): self.on_bar(m, self.last_tick.get(_c))
                elif self.objtype == objtype.renko:
                    @app.on_renko(code, self.renko_ticks)
                    def _renko(m, _c=code): self.on_renko(m, self.last_tick.get(_c))
                elif self.objtype == objtype.tick:
                    @app.on_tick(code)
                    def _tick(m, _c=code):
                        self.last_tick[_c] = m
                        self.on_tick(m, _c)

                if self.objtype in (objtype.bar, objtype.renko):
                    @app.on_tick(code)
                    def _cache(m, _c=code): self.last_tick[_c] = m
        self.on_init()

    def on_init(self): pass
    def on_bar(self, bar, tick=None): pass
    def on_renko(self, brick, tick=None): pass
    def on_tick(self, tick, code): pass

    def get_bars(self, code, cyc, n=100): return self.app.kline(code, int(cyc), n)
    def get_pos(self, code): return self.app.api.get_pos(self.name, code)

    def buy_open(self, code, v, p):
        self.app.api.buy(code, v, p); self.app.api.add_pos(self.name, code, v, 0)
    def sell_open(self, code, v, p):
        self.app.api.sell(code, v, p); self.app.api.add_pos(self.name, code, 0, v)
    def buy_close(self, code, v, p):
        self.app.api.buy_close(code, v, p); self.app.api.add_pos(self.name, code, 0, -v)
    def sell_close(self, code, v, p):
        self.app.api.sell_close(code, v, p); self.app.api.add_pos(self.name, code, -v, 0)


    @staticmethod
    def _series(bars, key="close"):
        return [b[key] for b in bars]

    # ---------- 基础均线 ----------
    @staticmethod
    def MA(bars, n):
        """简单移动平均，返回等长 list"""
        c = Strategy._series(bars, "close")
        out = [None] * len(c)
        s = 0.0
        for i, v in enumerate(c):
            s += v
            if i >= n:
                s -= c[i - n]
            if i >= n - 1:
                out[i] = s / n
        return out

    @staticmethod
    def EMA(bars, n):
        """指数移动平均，返回等长 list（第一根起就有值）"""
        c = Strategy._series(bars, "close")
        if not c: return []
        k = 2.0 / (n + 1)
        out = [None] * len(c)
        ema = c[0]
        out[0] = ema
        for i in range(1, len(c)):
            ema = c[i] * k + ema * (1 - k)
            out[i] = ema
        return out

    # ---------- MACD ----------
    @staticmethod
    def MACD(bars, short=12, long=26, m=9):
        """返回 (dif, dea, hist)，三者均与 bars 等长"""
        c = Strategy._series(bars, "close")
        L = len(c)
        if L < long:
            return [None]*L, [None]*L, [None]*L
        ema_s = Strategy.EMA(bars, short)
        ema_l = Strategy.EMA(bars, long)
        dif = [(ema_s[i] - ema_l[i]) if (ema_s[i] is not None and ema_l[i] is not None) else None
               for i in range(L)]
        # DEA = DIF 的 EMA(m)，跳过 None 段
        dea = [None] * L
        valid = [v for v in dif if v is not None]
        if valid:
            dea_valid = Strategy._ema_list(valid, m)
            j = 0
            for i in range(L):
                if dif[i] is not None:
                    dea[i] = dea_valid[j]
                    j += 1
        hist = [(dif[i] - dea[i]) * 2 if (dif[i] is not None and dea[i] is not None) else None
                for i in range(L)]
        return dif, dea, hist

    @staticmethod
    def _ema_list(series, n):
        """对纯数值 list 做 EMA，返回等长 list"""
        if not series: return []
        k = 2.0 / (n + 1)
        out = [None] * len(series)
        ema = series[0]
        out[0] = ema
        for i in range(1, len(series)):
            ema = series[i] * k + ema * (1 - k)
            out[i] = ema
        return out

    # ---------- KDJ ----------
    @staticmethod
    def KDJ(bars, n=9, m1=3, m2=3):
        """返回 (k, d, j)，三者均与 bars 等长"""
        h = Strategy._series(bars, "high")
        l = Strategy._series(bars, "low")
        c = Strategy._series(bars, "close")
        L = len(c)
        k_list, d_list, j_list = [None]*L, [None]*L, [None]*L
        if L < n: return k_list, d_list, j_list
        k_prev, d_prev = 50.0, 50.0
        for i in range(n - 1, L):
            hh = max(h[i - n + 1:i + 1])
            ll = min(l[i - n + 1:i + 1])
            rsv = 50.0 if hh == ll else (c[i] - ll) / (hh - ll) * 100
            k_prev = (m1 - 1) / m1 * k_prev + 1 / m1 * rsv
            d_prev = (m2 - 1) / m2 * d_prev + 1 / m2 * k_prev
            k_list[i], d_list[i], j_list[i] = k_prev, d_prev, 3 * k_prev - 2 * d_prev
        return k_list, d_list, j_list

    # ---------- RSI ----------
    @staticmethod
    def RSI(bars, n=14):
        """Wilder 平滑 RSI，返回等长 list"""
        c = Strategy._series(bars, "close")
        L = len(c)
        out = [None] * L
        if L < n + 1: return out
        gains, losses = 0.0, 0.0
        for i in range(1, n + 1):
            diff = c[i] - c[i - 1]
            if diff >= 0: gains += diff
            else: losses -= diff
        avg_g, avg_l = gains / n, losses / n
        out[n] = 100.0 if avg_l == 0 else 100 - 100 / (1 + avg_g / avg_l)
        for i in range(n + 1, L):
            diff = c[i] - c[i - 1]
            g = max(diff, 0)
            l = max(-diff, 0)
            avg_g = (avg_g * (n - 1) + g) / n
            avg_l = (avg_l * (n - 1) + l) / n
            out[i] = 100.0 if avg_l == 0 else 100 - 100 / (1 + avg_g / avg_l)
        return out

    # ---------- BOLL ----------
    @staticmethod
    def BOLL(bars, n=20, k=2):
        """返回 (mid, upper, lower)，三者均与 bars 等长"""
        c = Strategy._series(bars, "close")
        L = len(c)
        mid = Strategy.MA(bars, n)
        upper, lower = [None]*L, [None]*L
        for i in range(n - 1, L):
            seg = c[i - n + 1:i + 1]
            mean = mid[i]
            var = sum((x - mean) ** 2 for x in seg) / n
            std = var ** 0.5
            upper[i] = mean + k * std
            lower[i] = mean - k * std
        return mid, upper, lower

    # ---------- ATR（常用，顺带加上） ----------
    @staticmethod
    def ATR(bars, n=14):
        """平均真实波幅，返回等长 list"""
        h = Strategy._series(bars, "high")
        l = Strategy._series(bars, "low")
        c = Strategy._series(bars, "close")
        L = len(c)
        tr = [None] * L
        if L < 2: return tr
        tr[0] = h[0] - l[0]
        for i in range(1, L):
            tr[i] = max(h[i] - l[i], abs(h[i] - c[i-1]), abs(l[i] - c[i-1]))
        out = [None] * L
        if L < n: return out
        first = sum(tr[1:n+1]) / n
        out[n] = first
        for i in range(n + 1, L):
            out[i] = (out[i-1] * (n - 1) + tr[i]) / n
        return out
def run_in_threads(apps):
    """
    每个 app 一个线程。注意：
      - 若 ctp.dll 是单例（全局回调），多实例回调会互相覆盖 → 必须改多进程
      - 推荐先用 SimNow 两个账号测试
    """
    def _runner(a):
        try:
            a.run()
        except Exception as e:
            print("[app] 退出:", e)

    ts = [threading.Thread(target=_runner, args=(a,), daemon=True) for a in apps]
    for t in ts:
        t.start()
    for t in ts:
        t.join()




# from CtpLite import CtpLite, DataType, KlineCycle,Strategy
# app = CtpLite()                                      # 创建应用实例（不调 init 则读 config.ini）
# @app.on_bar("IM2612", 10)                          # 订阅 IM2612 的 60 秒 K 线（当前注释）
# def dual(m):                                       # 回调函数
    # print(m)                                       # 打印 K 线数据
# @app.on_bar("rb2701", 3)                           # 订阅 rb2701 的 3 秒 K 线
# def dual_ma(m):                                    # 回调函数
    # print(m)  
# app.run()





# -*- coding: utf-8 -*-
# from CtpLite import CtpLite, Strategy, objtype, cycle

# ============================== 策略1：MACD ==============================
class MACD(Strategy):                                   # 定义 MACD 策略类，继承策略基类 Strategy
    name = "MACD"                                        # 策略名（全局唯一，用于仓位隔离）
    codelist = ['rb2701', 'hc2701']                      # 该策略订阅的合约列表：螺纹、热卷
    objtype = objtype.bar                                # 事件类型：K 线（bar）
    cycle = cycle.Min5                                   # K 线周期：5 分钟

    def __init__(self, app):                             # 构造函数，接收 CtpLite 实例
        self.entry = {}                                  # 记录每个合约的入场价 {code: price}
        super().__init__(app)                            # 调基类构造：执行 bind() 注册回调 + on_init()

    def on_bar(self, bar, tick=None):                    # K 线回调：每根 5 分钟 K 线触发一次
        code = bar['symbol']                             # 当前 K 线所属合约代码
        bars = self.get_bars(code, self.cycle, 100)      # 拉取该合约最近 100 根 5 分钟 K 线
        if len(bars) < 35: return                        # 数据不足 35 根则直接返回（指标算不准）
        c = [b['close'] for b in bars]                   # 提取所有收盘价，组成列表
        ema = lambda p: sum(c[-p:]) / p                  # 简化版"EMA"：取最近 p 根收盘价均值（实为 SMA）
        dif, dea = ema(12) - ema(26), ema(9)             # DIF = 12 均 - 26 均；DEA 这里简单取最近 9 根均值
        pos, px = self.get_pos(code), c[-1]              # pos=该合约当前策略仓位；px=最新收盘价
        lq, sq = pos.get('pos_long', 0), pos.get('pos_short', 0)  # lq=多头持仓；sq=空头持仓
        if dif > dea and lq == 0:                        # 金叉（DIF 上穿 DEA）且当前无多头
            sq and self.buy_close(code, sq, px)          # 若有空头，先买平（sq 非 0 才执行）
            self.buy_open(code, 1, px); self.entry[code] = px  # 买开 1 手，并记录入场价
        elif dif < dea and sq == 0:                      # 死叉（DIF 下穿 DEA）且当前无空头
            lq and self.sell_close(code, lq, px)         # 若有多头，先卖平（lq 非 0 才执行）
            self.sell_open(code, 1, px); self.entry[code] = px  # 卖开 1 手，并记录入场价
        if code in self.entry:                           # 若有入场记录，检查止损
            if lq and px < self.entry[code] * 0.99: self.sell_close(code, lq, px)  # 多头亏损 1% 止损
            if sq and px > self.entry[code] * 1.01: self.buy_close(code, sq, px)   # 空头亏损 1% 止损


# ============================== 策略2：双均线 ==============================
class MA(Strategy):                                      # 定义双均线策略类，继承 Strategy
    name = "MA"                                          # 策略名
    codelist = ['rb2701', 'hc2701']                      # 订阅合约：螺纹、热卷
    objtype = objtype.bar                                # 事件类型：K 线
    cycle = cycle.Min5                                   # K 线周期：5 分钟

    def on_bar(self, bar, tick=None):                    # K 线回调
        code = bar['symbol']                             # 当前 K 线所属合约
        bars = self.get_bars(code, self.cycle, 40)       # 拉取最近 40 根 5 分钟 K 线
        if len(bars) < 31: return                        # 数据不足 31 根则返回（算 30 均线 + 前一根）
        f, s = self.MA(bars, 10), self.MA(bars, 30)      # 当前 10 均线、30 均线
        fp, sp = self.MA(bars[:-1], 10), self.MA(bars[:-1], 30)  # 前一根的 10 均线、30 均线（用于判断穿越）
        pos, px = self.get_pos(code), bars[-1]['close']  # pos=策略仓位；px=最新收盘价
        lq, sq = pos.get('pos_long', 0), pos.get('pos_short', 0)  # lq=多头持仓；sq=空头持仓
        if fp <= sp and f > s and lq == 0:               # 金叉：前一根 10<=30，当前 10>30，且无多头
            sq and self.buy_close(code, sq, px)          # 若有空头先买平
            self.buy_open(code, 1, px)                   # 买开 1 手
        elif fp >= sp and f < s and sq == 0:             # 死叉：前一根 10>=30，当前 10<30，且无空头
            lq and self.sell_close(code, lq, px)         # 若有多头先卖平
            self.sell_open(code, 1, px)                  # 卖开 1 手


# ============================== 策略3：砖型图 ==============================
class Renko(Strategy):                                   # 定义砖型图策略，继承 Strategy
    name = "Renko"                                       # 策略名
    codelist = ['rb2701', 'IM2612']                      # 订阅合约：螺纹、IM2612
    objtype = objtype.renko                              # 事件类型：砖型图
    renko_ticks = 3                                      # 每块砖 = 3 个 tick

    def __init__(self, app):                             # 构造函数
        self.streak = {}                                 # 记录每个合约连续同向砖数 {code: streak}
        super().__init__(app)                            # 调基类构造：注册回调 + on_init

    def on_renko(self, brick, tick=None):                # 砖型图回调：每生成一块砖触发一次
        print(brick)                                     # 打印砖块数据（调试用，看字段结构）
        # code, d, px = brick['symbol'], brick.get('direction', 0), brick['close']  # 取合约、方向、收盘价
        # cur = self.streak.get(code, 0)                 # 取当前连续同向计数
        # self.streak[code] = (cur + d) if cur * d > 0 else d  # 同向累加，反向重置
        # pos = self.get_pos(code)                       # 取策略仓位
        # lq, sq = pos.get('pos_long', 0), pos.get('pos_short', 0)  # 多头/空头持仓
        # if self.streak[code] >= 3 and lq == 0:         # 连续 3 块上涨砖且无多头
            # sq and self.buy_close(code, sq, px)        # 有空头先买平
            # self.buy_open(code, 1, px); self.streak[code] = 0  # 买开并重置计数
        # elif self.streak[code] <= -3 and sq == 0:      # 连续 3 块下跌砖且无空头
            # lq and self.sell_close(code, lq, px)       # 有多头先卖平
            # self.sell_open(code, 1, px); self.streak[code] = 0  # 卖开并重置计数


# ============================== 策略4：Tick 突破 ==============================
class TickBreak(Strategy):                               # 定义 Tick 突破策略，继承 Strategy
    name = "TickBreak"                                   # 策略名
    codelist = ['i2701', 'hc2701']                      # 订阅合约：螺纹、热卷
    objtype = objtype.tick                               # 事件类型：Tick

    def __init__(self, app):                             # 构造函数
        self.hist = {}                                   # 每个合约的价格历史 {code: [price, ...]}
        super().__init__(app)                            # 调基类构造

    def on_tick(self, tick, code):                       # Tick 回调：每笔行情触发一次
        print(tick)                                      # 打印 tick 数据（调试用）
        # px = tick.get('last_price', 0)                 # 取最新价
        # if px <= 0: return                             # 价格无效则忽略
        # h = self.hist.setdefault(code, [])             # 取该合约历史价格列表
        # if len(h) >= 30:                               # 历史够 30 笔才判断突破
            # pos = self.get_pos(code)                   # 取策略仓位
            # lq, sq = pos.get('pos_long', 0), pos.get('pos_short', 0)  # 多头/空头持仓
            # if px > max(h) and lq == 0:                # 向上突破且无多头
                # sq and self.buy_close(code, sq, px)    # 有空头先买平
                # self.buy_open(code, 1, px); self.hist[code] = []; return  # 买开并清空历史
            # if px < min(h) and sq == 0:                # 向下突破且无空头
                # lq and self.sell_close(code, lq, px)   # 有多头先卖平
                # self.sell_open(code, 1, px); self.hist[code] = []; return  # 卖开并清空历史
        # h.append(px)                                   # 把当前价加入历史
        # if len(h) > 30: h.pop(0)                       # 保持历史窗口 30 笔

class MACD2(Strategy):
    name = "MACD2"
    codelist = ['rb2701', 'hc2701']
    objtype = objtype.bar
    cycle = cycle.Min5

    def on_bar(self, bar, tick=None):
        code = bar['symbol']
        bars = self.get_bars(code, self.cycle, 100)
        if len(bars) < 35: return
        dif, dea, hist = self.MACD(bars, 12, 26, 9)
        if dif[-1] is None or dea[-1] is None: return
        pos, px = self.get_pos(code), bars[-1]['close']
        lq, sq = pos['pos_long'], pos['pos_short']
        if dif[-1] > dea[-1] and lq == 0:
            sq and self.buy_close(code, sq, px)
            self.buy_open(code, 1, px)
        elif dif[-1] < dea[-1] and sq == 0:
            lq and self.sell_close(code, lq, px)
            self.sell_open(code, 1, px)


class KDJStrategy(Strategy):
    name = "KDJ"
    codelist = ['rb2701']
    objtype = objtype.bar
    cycle = cycle.Min5

    def on_bar(self, bar, tick=None):
        code = bar['symbol']
        bars = self.get_bars(code, self.cycle, 100)
        if len(bars) < 15: return
        k, d, j = self.KDJ(bars, 9, 3, 3)
        if k[-1] is None or d[-1] is None: return
        pos, px = self.get_pos(code), bars[-1]['close']
        lq, sq = pos['pos_long'], pos['pos_short']
        # K 上穿 D 且 K < 30 视为超卖金叉
        if k[-2] is not None and k[-2] <= d[-2] and k[-1] > d[-1] and k[-1] < 30 and lq == 0:
            sq and self.buy_close(code, sq, px)
            self.buy_open(code, 1, px)
        elif k[-2] is not None and k[-2] >= d[-2] and k[-1] < d[-1] and k[-1] > 70 and sq == 0:
            lq and self.sell_close(code, lq, px)
            self.sell_open(code, 1, px)


class RSIStrategy(Strategy):
    name = "RSI"
    codelist = ['rb2701']
    objtype = objtype.bar
    cycle = cycle.Min5

    def on_bar(self, bar, tick=None):
        code = bar['symbol']
        bars = self.get_bars(code, self.cycle, 100)
        if len(bars) < 20: return
        rsi = self.RSI(bars, 14)
        if rsi[-1] is None: return
        pos, px = self.get_pos(code), bars[-1]['close']
        lq, sq = pos['pos_long'], pos['pos_short']
        if rsi[-1] < 30 and lq == 0:
            sq and self.buy_close(code, sq, px)
            self.buy_open(code, 1, px)
        elif rsi[-1] > 70 and sq == 0:
            lq and self.sell_close(code, lq, px)
            self.sell_open(code, 1, px)


class BOLLStrategy(Strategy):
    name = "BOLL"
    codelist = ['rb2701']
    objtype = objtype.bar
    cycle = cycle.Min5

    def on_bar(self, bar, tick=None):
        code = bar['symbol']
        bars = self.get_bars(code, self.cycle, 100)
        if len(bars) < 25: return
        mid, up, low = self.BOLL(bars, 20, 2)
        if mid[-1] is None: return
        pos, px = self.get_pos(code), bars[-1]['close']
        lq, sq = pos['pos_long'], pos['pos_short']
        # 突破上轨做多，跌破下轨做空（趋势跟随）
        if px > up[-1] and lq == 0:
            sq and self.buy_close(code, sq, px)
            self.buy_open(code, 1, px)
        elif px < low[-1] and sq == 0:
            lq and self.sell_close(code, lq, px)
            self.sell_open(code, 1, px)
# ============================== 入口 ==============================
if __name__ == "__main__":                               # 脚本主入口
    app = CtpLite()                                       # 创建应用实例（不调 init 则读 config.ini）
    # app.init(broker_id="9999", user_id="123", password="***@",       # 显式登录（注释掉则用 config.ini）
    #          app_id="simnow_client_test", auth_code="0"*16,          # 应用ID / 授权码
    #          td_addr="tcp://182.254.243.31:40001",                   # 交易前置地址
    #          md_addr="tcp://182.254.243.31:40011")                   # 行情前置地址

    MACD(app)                                          # 启用 MACD 策略
    MA(app)                                            # 启用 双均线策略
    Renko(app)                                         # 启用 砖型图策略
    TickBreak(app)                                     # 启用 Tick 突破策略
    
    @app.on_bar("IM2612", 60)                          # 订阅 IM2612 的 60 秒 K 线（当前注释）
    def dual(m):                                       # 回调函数
        print(m)                                       # 打印 K 线数据
    @app.on_bar("rb2701", 3)                           # 订阅 rb2701 的 3 秒 K 线
    def dual_ma(m):                                    # 回调函数
        print(m)                                       # 打印 K 线数据
    @app.on_renko("IM2612", 10)                          # 订阅 IM2612 的砖型图，每块砖 10 个 tick
    def on_renko(m):                                     # 砖型图回调函数
        print(m)                                         # 打印砖块数据
    @app.on_renko("MO2612-P-5700", 5)                  # 订阅 MO2612-P-5700 的 5-tick 砖
    def on_renko(m):                                   # 回调函数
        print(m)                                       # 打印砖块数据
    @app.on_renko("MO2612-P-5700", 20)                 # 订阅 MO2612-P-5700 的 20-tick 砖
    def on_renko(m):                                   # 回调函数
        print(m)                                       # 打印砖块数据
        if m.get("direction") == 1:                    # 若砖块方向为上涨
            app.buy(m.get("symbol"), 1, m.get("close")) # 买入开仓
        else:                                          # 否则（下跌）
            app.buy_close(m.get("symbol"), 1, m.get("close"))  # 平仓
    @app.on_tick("MO2611-C-5700")                      # 订阅期权 tick
    def on_tick(m):                                    # 回调函数
        print(m)                                       # 打印 tick 数据
    @app.on_tick("jm2701")                             # 订阅焦煤 tick
    def on_tick(m):                                    # 回调函数
        print(m)                                       # 打印 tick 数据
    @app.on_order()                                    # 注册委托回调
    def on_order(m):                                   # 回调函数
        print("[order]", m.get("order_status"))        # 打印委托状态
    @app.on_pos()                                        # 注册单合约持仓回调（不带参数 = 所有合约）
    def on_pos(m):                                       # 回调函数
        print(m.get("symbol"), m.get("long_floating_pnl",0), m.get("short_floating_pnl",0))  # 打印合约、多头浮盈、空头浮盈
    @app.on_poslist()                                  # 注册全部持仓回调（当前注释）
    def on_poslist(m):                                 # 回调函数
        print(m)                                       # 打印全部持仓
    @app.on_account()                                  # 注册账户资金回调
    def on_account(m):                                 # 回调函数
        print(m)                                       # 打印账户信息
        print("[account] position_pnl =", m.get("position_pnl"))  # 打印持仓盈亏
    app.run()
