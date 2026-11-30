/** 流测试共享的 WebSocket 替身：transport 与 provider 两份用例共用这一份。 */
export class FakeSocket {
  readyState = WebSocket.OPEN;
  /** 发出去的每一帧：重发订阅那条出路要断言"真的又发了一份载荷"。 */
  readonly sent: string[] = [];
  private readonly listeners = new Map<string, Array<() => void>>();

  addEventListener(type: string, listener: () => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  close() {
    this.emit("close");
  }

  emit(type: string) {
    this.listeners.get(type)?.forEach((listener) => listener());
  }

  send(payload: string) {
    this.sent.push(payload);
  }
}
