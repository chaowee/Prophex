/**
 * 行情数据的字节数格式化：覆盖卡与存储面板共用一份。
 *
 * 只有 B/KB/MB/GB 四档与一位小数——本地行情库的量级不会到 TB，多出来的档位只会让同一块
 * 界面上出现两种写法。
 */

const BYTE_UNITS = ["B", "KB", "MB", "GB"];

export function formatBytes(bytes: number): string {
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < BYTE_UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${unit === 0 ? value : value.toFixed(1)} ${BYTE_UNITS[unit]}`;
}
