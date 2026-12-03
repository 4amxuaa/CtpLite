# 📘 CTP 多策略量化框架

**版本**：v2.0
**适用平台**：Windows 64-bit / Python 3.7+
**交流 QQ 群**：`145993013`
**微信公众号**：`投图匠`

---

## 1. 框架简介
“市面上不缺纯 Python 的接口封装，也不缺重型庞大的交易终端。但缺一个专为个人交易者打造的、底层由 C++ 强力驱动、极简且直接的 CTP 量化底座。这就是 CtpLite。”


本框架通过 `ctypes` 将底层高性能的 C++ `ctp.dll` 包装成 Python 对象，支持**多策略 / 多合约 / 多账号**并行，且完全兼容传统的单策略写法。核心由以下三层架构组成：

1. **`Api` (底层通讯)**：直接持有 DLL，负责登录、订阅、下单、K 线拉取和仓位账本。单实例对应一个账号。
2. **`CtpLite` (事件中心)**：事件分发中心。使用装饰器（如 `@app.on_bar`）注册回调，通过 `app.run()` 进入主循环。
3. **`Strategy` (策略基类)**：面向对象封装。子类只需声明 `codelist`、`objtype`、`cycle` 等属性并重写 `on_bar` 等方法即可。

> **💡 核心设计（仓位隔离）**：
> 仓位账本以 `(策略名, 合约)` 为键进行完全隔离。同一个账号下，多个策略对同一个合约各自记账、互不踩踏；真实持仓以 `on_pos` / `on_order` 柜台回报为准。

---

## 2. 目录结构与依赖说明

> **⚠️ 重要提示**：在 Windows 环境下，CTP 原生接口依赖官方动态库。你必须在项目根目录下放置以下三个核心 DLL 文件（**位数必须与 Python 解释器一致**，否则会报 `OSError: [WinError 193]`）：

```text
your_project/
├── CtpLite.py               # 框架核心文件 (Python 接口)
├── ctp.dll                 # 本框架封装的 C++ 核心引擎
├── thostmduserapi_se.dll   # 上期技术官方：行情 API 库
├── thosttraderapi_se.dll   # 上期技术官方：交易 API 库
├── config.ini              # 登录配置（可选，用 InitEx 时不需要）
└── strategies/             # 你的策略文件（可选）
```

### 2.1 `config.ini` 格式示例
```ini
broker_id = 9999
user_id   = 123456
password  = ******
td_addr   = tcp://182.254.243.31:40001
md_addr   = tcp://182.254.243.31:40011
app_id    = simnow_client_test
auth_code = 0000000000000000
```

---

## 3. 快速开始 (Quick Start)

### 3.1 单策略（老写法，零修改）
不使用 `Strategy` 基类，策略名默认为 `"default"`。

```python
from CtpLite import CtpLite

app = CtpLite()          # 不调 init 则自动读取 config.ini

@app.on_bar("rb2701", 3)
def on_bar(m):
    print("K线:", m["symbol"], m["close"])

@app.on_tick("i2701")
def on_tick(m):
    print("Tick:", m["instrument_id"], m["last_price"])

@app.on_renko("IM2612", 5)
def on_renko(m):
    print("砖:", m["direction"], m["close"])
    # if m["direction"] == 1:
    #     app.buy(m["symbol"], 1, m["close"])

app.run()
```

### 3.2 多策略（Strategy 基类）
继承 `Strategy`，声明类属性，重写回调。实例化即注册。

```python
from CtpLite import CtpLite, Strategy, objtype, cycle

class MACross(Strategy):
    name = "ma_cross"           # 策略名，全局唯一，用于隔离仓位
    codelist = ["rb2701"]       # 合约列表
    objtype = objtype.bar       # 事件类型
    cycle = cycle.Min5          # K线周期

    def on_init(self):
        self.fast, self.slow = [], []

    def on_bar(self, bar, tick=None):
        code = bar["symbol"]
        bars = self.get_bars(code, self.cycle, 100)
        if len(bars) < 30:
            return
        c = [b["close"] for b in bars]
        f = sum(c[-10:]) / 10
        s = sum(c[-30:]) / 30
        pos = self.get_pos(code)
        px = c[-1]
        if f > s and pos["pos_long"] == 0:
            if pos["pos_short"]: self.buy_close(code, pos["pos_short"], px)
            self.buy_open(code, 1, px)
        elif f < s and pos["pos_short"] == 0:
            if pos["pos_long"]: self.sell_close(code, pos["pos_long"], px)
            self.sell_open(code, 1, px)

if __name__ == "__main__":
    app = CtpLite()
    MACross(app)        # 实例化即注册，自动订阅 rb2701 的 Min5 K线 + tick
    app.run()
```

### 3.3 多账号多实例
每个账号一个 `CtpLite` 实例，各自跑线程。

```python
from CtpLite import CtpLite, Strategy, objtype, cycle, run_in_threads

def make_app(user, pwd):
    return CtpLite().init(
        broker_id="9999", user_id=user, password=pwd,
        app_id="simnow_client_test", auth_code="0"*16,
        td_addr="tcp://182.254.243.31:40001",
        md_addr="tcp://182.254.243.31:40011",
    )

app_a = make_app("A_user", "A_pwd")
app_b = make_app("B_user", "B_pwd")

# 分别给 A 和 B 绑定策略...
AStrategy(app_a)
BStrategy(app_b)
run_in_threads([app_a, app_b])
```
> **⚠️ DLL 单例问题**：如果两个实例的回调互相覆盖（行情串号），说明你的 `ctp.dll` 是进程级单例。此时必须改用**多进程**（每个账号起一个 Python 进程）。

---

## 4. 核心 API 速查

### 4.1 `CtpLite` 主类
| 方法 | 说明 |
| :--- | :--- |
| `init(**kw)` | 显式登录。不调用则读 `config.ini` |
| `strategy(name)` | 上下文管理器，绑定策略名 |
| `on_bar(symbol, period)` | 注册 K 线回调 |
| `on_tick(symbol)` | 注册 Tick 回调 |
| `on_renko(symbol, ticks)` | 注册砖型图回调 |
| `on_order()` / `on_pos()` / `on_poslist()` / `on_account()` | 交易与账户事件回调 |
| `buy/sell/buy_close/sell_close` | 委托下单接口 |
| `set(s, target, p, lot=1)` | 净仓位目标模式（自动先平后开） |
| `kline(s, p, n=100)` | 拉取历史 K 线 |
| `run()` | 启动主循环（阻塞监听） |

### 4.2 `Strategy` 策略基类
| 属性 / 方法 | 说明 |
| :--- | :--- |
| `name` | 策略名（唯一，用于仓位隔离） |
| `codelist` | 合约列表 |
| `objtype` / `cycle` / `renko_ticks` | 声明事件类型与周期 |
| `on_init()` | 绑定后调用一次（初始化变量） |
| `get_bars(code, cycle, n)` | 拉取历史 K 线 |
| `get_pos(code)` | 获取 `{pos_long, pos_short}` |
| **内置指标库** | `MA`, `EMA`, `MACD`, `KDJ`, `RSI`, `BOLL`, `ATR` |
| `buy_open / sell_open / buy_close / sell_close` | 四类下单，自动更新本地账本 |

---

## 5. 编写策略实战指南

### 5.1 自定义多周期/多事件组合（重写 `bind`）
基类默认按 `objtype` 注册一种事件。若策略需要同时处理 K 线和 Tick，或者不同合约使用不同周期，可以重写 `bind()`：

```python
class Multi(Strategy):
    name = "multi"
    
    def __init__(self, app):
        self.state = {}
        super().__init__(app)

    def bind(self):
        app = self.app
        with app.strategy(self.name):
            @app.on_bar("rb2701", 60)      # 1 分钟
            def _a(m): self.on_bar_a(m)

            @app.on_bar("rb2701", 300)     # 5 分钟
            def _b(m): self.on_bar_b(m)

            @app.on_tick("rb2701")
            def _t(m): self.on_tick_rb(m)

    def on_bar_a(self, m): pass
    def on_bar_b(self, m): pass
    def on_tick_rb(self, m): pass
```
> **注意**：重写 `bind()` 时，务必用 `with app.strategy(self.name):` 包裹，否则仓位隔离会失效。

### 5.2 砖型图与 Tick 突破
框架支持底层直接推送的 Renko 砖型图（`objtype.renko`），以及最精细的 Tick 突破策略（`objtype.tick`）。详见框架源码内的 `RenkoTrend` 与 `TickBreak` 示例。

---

## 6. 仓位模型与风控建议

框架提供两套仓位模型，按需选用：

1. **多空分开（推荐，`Strategy` 基类默认）**
   `get_pos(code)` 返回 `{"pos_long": 2, "pos_short": 0}`。
   用 `buy_open / sell_open / buy_close / sell_close` 操作。每次下单即时更新本地账本。
2. **净仓位模式（`app.set`）**
   `set(symbol, target, price)`：`target` 为净仓位（多正空负），框架自动先平后开。

> **⚠️ 本地账本 ≠ 真实持仓**：
> 本地账本按策略隔离，仅用于策略逻辑判断。真实持仓必须以 `on_pos` / `on_order` 柜台回报为准。实盘建议：在 `on_order` 里核对 `order_status == "全部成交"`。

---

## 7. 常见坑与 FAQ

**Q1：报错 `OSError: [WinError 193]`？**
A：32 位 Python 只能加载 32 位 DLL，64 位 Python 只能加载 64 位 DLL（`ctp.dll` 及两个底层 CTP 库都要一致）。

**Q2：收不到 K 线回调？**
A：`period` 整数与 DLL 编码不一致。打印一条原始 K 线消息，看 `m["period"]` 的值，调整 `cycle` 枚举。

**Q3：多策略同一合约仓位串了？**
A：没用 `strategy` 上下文或基类。请用 `with app.strategy(name)` 或继承 `Strategy`。

**Q4：策略没收到回调？**
A：类属性在 `super().__init__` 之后才设置。请先设 `codelist/objtype/cycle`，再调 `super().__init__(app)`。

**Q5：怎么回测？**
A：当前为实盘/模拟框架。建议把策略逻辑抽成纯函数，用历史数据驱动，复用 `on_bar`，替换 `get_bars/buy_open` 为回测引擎实现。

**Q6：Ctrl+C 能干净退出吗？**
A：可以。`app.run()` 捕获 `KeyboardInterrupt`，自动调用 `api.stop()` 释放 DLL。

---
📢 **更多深入实战技巧、C++底层源码拆解、高频策略分享：**
👉  QQ 交流群：**`145993013`**
👉 微信搜索并关注公众号：**`投图匠`**
