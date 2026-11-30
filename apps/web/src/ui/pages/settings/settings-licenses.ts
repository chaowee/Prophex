import licenseText from "../../../../../../LICENSE?raw";
import cvaLicense from "../../../../../../notices/class-variance-authority/LICENSE.txt?raw";
import expatLicense from "../../../../../../notices/expat/COPYING.txt?raw";
import klineLicense from "../../../../../../notices/klinecharts/LICENSE.txt?raw";
import klineLightweightLicense from "../../../../../../notices/klinecharts/LICENSE-lightweight-charts.txt?raw";
import klineNotice from "../../../../../../notices/klinecharts/NOTICE.txt?raw";
import libffiLicense from "../../../../../../notices/libffi/LICENSE?raw";
import opensslLicense from "../../../../../../notices/openssl/LICENSE.txt?raw";
import sqlitePublicDomain from "../../../../../../notices/sqlite/PUBLIC-DOMAIN.txt?raw";
import tclLicense from "../../../../../../notices/tcl/license.terms?raw";
import vcruntimeNotice from "../../../../../../notices/vcruntime/README.md?raw";
import zlibLicense from "../../../../../../notices/zlib/LICENSE.txt?raw";

import type { OutputLanguage } from "@/generated/gateway-contracts";
import { translate } from "@/ui/lib/i18n/ui-language";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";

/**
 * 许可面板的正文装配：分隔头与收尾句按界面语言出；许可正文本身是法律原文，逐字保留、不翻译。
 * 独立成按需加载模块，不在应用首屏主包中驻留全部第三方许可原文。
 */
export function buildLicenseDetailText(language: OutputLanguage): string {
  const resolved = normalizeOutputLanguage(language);
  const header = (title: string) => `===== ${title} =====`;
  return [
    header(translate("项目许可 · Apache-2.0", resolved)),
    licenseText,
    header("KLineCharts · Apache-2.0"),
    klineLicense,
    header("KLineCharts NOTICE"),
    klineNotice,
    header("KLineCharts / TradingView Lightweight Charts · Apache-2.0"),
    klineLightweightLicense,
    header("class-variance-authority · Apache-2.0"),
    cvaLicense,
    header("OpenSSL · Apache-2.0"),
    opensslLicense,
    header("libffi · MIT"),
    libffiLicense,
    header("expat · MIT"),
    expatLicense,
    header(translate("zlib · zlib 许可", resolved)),
    zlibLicense,
    header(translate("Tcl/Tk · BSD 风格", resolved)),
    tclLicense,
    header(translate("SQLite · 公有领域", resolved)),
    sqlitePublicDomain,
    header(translate("Microsoft VC runtime · 专有再分发条款", resolved)),
    vcruntimeNotice,
    header(translate("其余组件", resolved)),
    translate("其余组件的许可全文随 vendor/wheels 与 vendor/python 分发；上表已逐项标注许可名。", resolved),
  ].join("\n\n");
}
