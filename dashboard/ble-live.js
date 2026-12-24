/* Local Mac dashboard to encrypted BLE transport. All GATT operations run in order. */
class BoardBleLive {
  static characteristic = "a32f5a7f-f210-483d-85b8-383154f89f20";

  constructor(board, changed, deviceName = () => null) {
    this.board = board;
    this.changed = changed;
    this.deviceName = deviceName;
    this.running = false;
    this.device = null;
    this.key = "agent-board-ble-live-" + board;
  }

  async restore() {
    try {
      const id = localStorage.getItem(this.key);
      if (!id) return;
      if (!navigator.bluetooth?.getDevices) {
        this.changed(boardText("이 Chrome에서는 새로고침 후 BLE 작업 전송 시작을 다시 눌러 주세요."));
        return;
      }
      const devices = await navigator.bluetooth.getDevices();
      const device = devices.find(item => item.id === id);
      if (device) this.start(device);
      else this.changed(boardText("BLE 작업 전송 시작을 눌러 보드를 다시 선택하세요."));
    } catch {
      this.changed(boardText("BLE 작업 전송 시작을 눌러 보드를 다시 선택하세요."));
    }
  }

  async start(remembered) {
    if (this.running) return;
    this.running = true;
    this.changed(boardText("BLE 보드를 선택하세요."));
    try {
      this.device = remembered || await navigator.bluetooth.requestDevice({
        filters:boardBluetoothFilters(this.board, this.deviceName())
      });
      if (!this.running) return;
      const run = async lock => {
        if (!lock) throw Error(boardText("다른 대시보드 탭에서 BLE 작업 전송을 사용 중이에요."));
        await this.connectLoop();
      };
      if (navigator.locks) await navigator.locks.request(this.key, {ifAvailable:true}, run);
      else await run(true);
    } catch (error) {
      this.running = false;
      this.changed(error.name === "NotFoundError" ? boardText("기기 선택을 취소했어요.") : boardText(error.message));
    } finally {
      this.running = false;
      if (this.device?.gatt.connected) this.device.gatt.disconnect();
    }
  }

  async connectLoop() {
    let failures = 0;
    while (this.running) {
      try {
        this.changed(boardText("BLE 연결 중 · Mac이 요청하면 보드의 코드를 입력하세요."));
        const server = await this.device.gatt.connect();
        const service = await server.getPrimaryService(BLE_SERVICE);
        this.channel = await service.getCharacteristic(BoardBleLive.characteristic).catch(error => {
          console.warn("BLE live characteristic", error.name, error.message);
          throw Error(boardText("BLE 작업 전송을 지원하는 새 펌웨어가 필요해요."));
        });
        try { localStorage.setItem(this.key, this.device.id); } catch {}
        while (this.running && server.connected) {
          const report = await this.readReport();
          if (report.model !== this.board) throw Error(boardText("선택한 보드 모델을 확인하세요."));
          const response = await fetch("/api/ble-live/" + this.board, {
            method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({report})
          });
          const next = await response.json();
          if (!response.ok) throw Error(boardText(next.error || "Mac 응답 없음"));
          if (next.packet) {
            this.changed(boardText("BLE로 채팅과 화면 설정을 전송하고 있어요."));
            const bytes = Uint8Array.from(atob(next.packet), char => char.charCodeAt(0));
            await this.sendPacket(bytes, next.revision);
          } else {
            await this.channel.writeValueWithResponse(Uint8Array.of(0));
            this.changed(boardText(next.usb ? "USB 연결 중 · 케이블을 빼면 BLE로 작업 상태를 받아요."
              : "BLE 작업 전송 중 · 이 Chrome 탭을 열어 두세요."));
            failures = 0;
          }
          await this.pause(1800);
        }
      } catch (error) {
        if (!this.running) break;
        console.warn("BLE task sync", error.name, error.message);
        if (/펌웨어|firmware/.test(error.message)) throw error;
        failures++;
        this.changed(boardText("BLE 다시 연결 중 · 보드 전원과 거리를 확인하세요."));
        if (this.device?.gatt.connected) this.device.gatt.disconnect();
        await this.pause(Math.min(12000, 1500 * failures));
      }
    }
  }

  async readReport() {
    const value = await this.channel.readValue();
    const report = JSON.parse(new TextDecoder().decode(value));
    if (report.version !== 1) throw Error(boardText("보드의 응답 형식이 올바르지 않아요."));
    return report;
  }

  async sendPacket(bytes, revision) {
    let hash = 2166136261;
    for (const value of bytes) hash = Math.imul(hash ^ value, 16777619) >>> 0;
    const begin = new Uint8Array(41);
    begin[0] = 1;
    begin.set(new TextEncoder().encode(revision), 1);
    const header = new DataView(begin.buffer);
    header.setUint32(33, bytes.length, true);
    header.setUint32(37, hash, true);
    await this.channel.writeValueWithResponse(begin);
    for (let offset = 0; offset < bytes.length; offset += 175) {
      if (!this.running) throw Error("Stopped");
      const chunk = bytes.subarray(offset, offset + 175);
      const packet = new Uint8Array(chunk.length + 5);
      packet[0] = 2;
      new DataView(packet.buffer).setUint32(1, offset, true);
      packet.set(chunk, 5);
      await this.channel.writeValueWithResponse(packet);
    }
    await this.channel.writeValueWithResponse(Uint8Array.of(3));
    let lastReport;
    for (let tries = 0; tries < 60 && this.running; tries++) {
      await this.pause(150);
      const report = await this.readReport();
      lastReport = report;
      if (report.result === 3) throw Error(boardText("보드가 BLE 전송을 확인하지 못했어요."));
      if (report.revision === revision) return;
    }
    console.warn("BLE transfer acknowledgement", JSON.stringify({
      result:lastReport?.result, received:lastReport?.received, bytes:bytes.length, usb:lastReport?.usb
    }));
    throw Error(boardText("보드 응답 대기 시간이 지났어요."));
  }

  pause(ms) {
    return new Promise(resolve => {
      this.resume = resolve;
      this.timer = setTimeout(resolve, ms);
    });
  }

  stop() {
    this.running = false;
    clearTimeout(this.timer);
    this.resume?.();
    try { localStorage.removeItem(this.key); } catch {}
    if (this.device?.gatt.connected) this.device.gatt.disconnect();
    this.changed(boardText("BLE 작업 전송을 중지했어요."));
  }
}
