"""行情库对外暴露的调用错误：路由与服务共用，避免上层直接依赖存储实现模块。"""

from __future__ import annotations


class InvalidSymbolError(ValueError):
    """标的格式不合法。**它是调用方的问题（422），不是"行情不可用"（503）**。

    仍然是 `ValueError` 子类：调用方原有的 `except ValueError` 兜底不会因此破裂，只是路由那一层
    多了一条更精确的分支。
    """


class UnsupportedTimeframeError(ValueError):
    """周期不在支持列表里。同上：调用方写错了参数，不是行情够不着。"""


class UnknownStoreError(KeyError):
    """本机没有这个交易对的任何库文件。

    清理请求找不到对象（404）与"文件删不掉"是两件事：前者是这一次请求指错了地方，
    后者是文件系统此刻不让删（见 `StoreFileBusyError`）。
    """

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        super().__init__(symbol)


class StoreFileBusyError(RuntimeError):
    """操作系统拒绝删除（Windows 上文件仍被连接占用）。

    调用方该做的是稍后再试，而不是把这次当作"库里没有数据"——文件还在，账也还在。
    """

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        super().__init__(f"market store file is in use: {symbol}")
