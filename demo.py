from CtpApp import CtpApp

app = CtpApp()
# 显式登录（不想写就删掉这一行，回退 config.ini）
# app.init(
    # broker_id="9999",
    # user_id="123",
    # password="***@",
    # app_id="simnow_client_test",
    # auth_code="0000000000000000",
    # td_addr="tcp://182.254.243.31:40001",
    # md_addr="tcp://182.254.243.31:40011"
# )
@app.on_bar("IM2612", 2) #订阅10秒k线
def dual(m):
    print(m)
# @app.on_bar("rb2701", 3) #订阅3秒k线
# def dual_ma(m):
    # print(m)
# @app.on_renko("IM2612", 3) #订阅砖型图3个tick
# def on_renko(m):
    # print(m)
    
@app.on_renko("MO2612-P-5700", 5) #订阅砖型图5个tick
def on_renko(m):
    print(m)    
    
@app.on_renko("MO2612-P-5700", 20) #订阅砖型图5个tick
def on_renko(m):
    print(m)
    # if m.get("direction") == 1:
        # app.buy(m.get("symbol"), 1 m.get("close")) #买入开仓
    # else:
        # app.buy_close(m.get("symbol"), 1 m.get("close")) #平仓
# @app.on_tick("MO2611-C-5700") #行情tick
# def on_tick(m):
    # print(m)
# @app.on_tick("jm2701") #行情tick
# def on_tick(m):
#     print(m)
# @app.on_order()  # 委托状态
# def on_order(m):
    # print("[order]", m.get("order_status"))
# @app.on_pos()   #单合约持仓
# def on_pos(m):
#     print(m.get("symbol"), m.get("long_floating_pnl",0), m.get("short_floating_pnl",0))
# @app.on_poslist()    #全部持仓
# def on_poslist(m):
    # print(m)
# @app.on_account()  #账户资金
# def on_account(m):
#     print(m)
#     print("[account] position_pnl =", m.get("position_pnl"))

app.run()