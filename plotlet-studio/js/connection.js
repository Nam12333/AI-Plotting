// Verbindungen zum Plotter: Web Serial (USB), Web Bluetooth (BLE) und ein Simulator.
// Gemeinsame Schnittstelle: connect(), disconnect(), send(line, timeoutMs) -> Promise (löst bei "OK" auf)
var PL = window.PL || (window.PL = {});

PL.connection = (function () {
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  class TimeoutError extends Error {}

  class SerialLink {
    constructor(opts, log, onLost) {
      this.opts = opts; this.log = log; this.onLost = onLost;
      this.kind = 'serial';
      this.port = null; this.reader = null; this.writer = null;
      this.buf = ''; this.waiter = null; this.closing = false;
    }
    static supported() { return 'serial' in navigator; }
    async connect() {
      const port = await navigator.serial.requestPort({});
      await port.open({ baudRate: Number(this.opts.baud) || 115200 });
      this.port = port;
      this.writer = port.writable.getWriter();
      this.closing = false;
      this.readLoop();
      navigator.serial.addEventListener('disconnect', this._onDisc = e => {
        if (e.target === this.port) this.lost('USB-Verbindung getrennt');
      });
      // Arduino Nano startet beim Öffnen des Ports neu – kurz warten, bis der Bootloader fertig ist.
      if (this.opts.resetDelay > 0) {
        this.log(`Warte ${this.opts.resetDelay} ms auf Neustart des Controllers …`, 'info');
        await sleep(this.opts.resetDelay);
      }
      this.buf = '';
      const info = port.getInfo ? port.getInfo() : {};
      return info.usbVendorId ? `USB ${info.usbVendorId.toString(16)}:${(info.usbProductId || 0).toString(16)}` : 'USB-Seriell';
    }
    async readLoop() {
      const dec = new TextDecoder();
      while (this.port && this.port.readable && !this.closing) {
        try {
          this.reader = this.port.readable.getReader();
          while (true) {
            const { value, done } = await this.reader.read();
            if (done) break;
            this.buf += dec.decode(value, { stream: true });
            let k;
            while ((k = this.buf.indexOf('\n')) >= 0) {
              const line = this.buf.slice(0, k).replace(/\r$/, '');
              this.buf = this.buf.slice(k + 1);
              this.onLine(line);
            }
          }
        } catch (e) {
          if (!this.closing) this.log('Lesefehler: ' + e.message, 'warn');
        } finally {
          try { this.reader.releaseLock(); } catch (e) {}
          this.reader = null;
        }
        if (!this.closing) await sleep(50);
      }
    }
    onLine(line) {
      if (line.trim() === 'OK') {
        if (this.waiter) { const w = this.waiter; this.waiter = null; w.resolve(); }
        else this.log('Unerwartetes OK', 'dim');
      } else if (line.trim() === 'ERR' && this.waiter) {
        // Manche Firmware-Varianten melden unverständliche Befehle mit ERR statt zu schweigen
        const w = this.waiter; this.waiter = null;
        w.reject(new Error('Plotter meldet ERR – Befehl nicht verstanden'));
      } else if (line.trim()) this.log('← ' + line, 'dim');
    }
    async send(line, timeout) {
      if (!this.writer) throw new Error('Nicht verbunden');
      if (this.waiter) throw new Error('Es läuft bereits ein Befehl');
      const p = new Promise((resolve, reject) => {
        const t = setTimeout(() => { if (this.waiter && this.waiter.resolve === res) { this.waiter = null; reject(new TimeoutError('Zeitüberschreitung bei „' + line + '“')); } }, timeout);
        const res = () => { clearTimeout(t); resolve(); };
        this.waiter = { resolve: res, reject: e => { clearTimeout(t); reject(e); } };
      });
      await this.writer.write(new TextEncoder().encode(line + '\n'));
      return p;
    }
    lost(msg) {
      if (this.closing) return;
      this.cleanup();
      this.onLost(msg);
    }
    cleanup() {
      this.closing = true;
      if (this.waiter) { this.waiter.reject(new Error('Verbindung getrennt')); this.waiter = null; }
      if (this._onDisc) navigator.serial.removeEventListener('disconnect', this._onDisc);
    }
    async disconnect() {
      this.cleanup();
      try { if (this.reader) await this.reader.cancel(); } catch (e) {}
      try { if (this.writer) { this.writer.releaseLock(); } } catch (e) {}
      try { if (this.port) await this.port.close(); } catch (e) {}
      this.port = null; this.writer = null;
    }
  }

  class BleLink {
    constructor(opts, log, onLost) {
      this.opts = opts; this.log = log; this.onLost = onLost;
      this.kind = 'ble'; this.device = null; this.ch = null; this.busy = false;
    }
    static supported() { return 'bluetooth' in navigator; }
    async connect() {
      const o = this.opts;
      this.device = await navigator.bluetooth.requestDevice({
        filters: [{ namePrefix: o.namePrefix }],
        optionalServices: [o.serviceUUID]
      });
      this.device.addEventListener('gattserverdisconnected', this._onDisc = () => {
        if (!this.closing) { this.closing = true; this.onLost('Bluetooth-Verbindung getrennt'); }
      });
      this.closing = false;
      const server = await this.device.gatt.connect();
      const service = await server.getPrimaryService(o.serviceUUID);
      this.ch = await service.getCharacteristic(o.characteristicUUID);
      return this.device.name || 'BLE-Plotter';
    }
    async send(line, timeout) {
      if (!this.ch) throw new Error('Nicht verbunden');
      const t0 = performance.now();
      const enc = new TextEncoder().encode(line);
      if (this.ch.writeValueWithResponse) await this.ch.writeValueWithResponse(enc);
      else await this.ch.writeValue(enc);
      // Die Firmware überschreibt den Wert mit "OK", sobald der Befehl fertig ist
      const dec = new TextDecoder();
      let wait = 20;
      while (true) {
        if (this.closing) throw new Error('Verbindung getrennt');
        if (performance.now() - t0 > timeout) throw new TimeoutError('Zeitüberschreitung bei „' + line + '“');
        try {
          const v = dec.decode(await this.ch.readValue());
          if (v.trim() === 'OK') return;
        } catch (e) {
          if (this.closing) throw e;
        }
        await sleep(wait);
        wait = Math.min(150, wait * 1.5);
      }
    }
    async disconnect() {
      this.closing = true;
      try { if (this.device && this.device.gatt.connected) this.device.gatt.disconnect(); } catch (e) {}
      this.device = null; this.ch = null;
    }
  }

  // Simuliert den Plotter: antwortet nach der geschätzten Zeit (geteilt durch den Tempo-Faktor)
  class SimLink {
    constructor(opts, log) { this.opts = opts; this.log = log; this.kind = 'sim'; }
    static supported() { return true; }
    async connect() { return 'Simulator'; }
    async send(line, timeout, estMs) {
      const f = Math.max(1, Number(this.opts.simSpeed) || 20);
      await sleep(Math.min(2000, (estMs || 20) / f));
    }
    async disconnect() {}
  }

  return { SerialLink, BleLink, SimLink, TimeoutError };
})();
