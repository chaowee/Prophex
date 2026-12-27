# Rust 依赖许可清单（机器生成）

> 由 `scripts/licenses/scan-rust-licenses.mjs` 通过 `cargo metadata --locked --filter-platform
> x86_64-pc-windows-msvc` 枚举依赖包，许可文件从 Cargo registry 中对应包目录逐字复制到本目录，换行统一为 LF。
> 包内没有许可文件的 crate 使用 `scripts/licenses/manual/rust/` 保存的上游/标准正文。

- 依赖数：288
- 已落文本：288 个包的 514 份许可文件

| crate@版本 | Cargo.toml license | 落盘许可文件 | 文本来源 | 源码仓库 |
|---|---|---|---|---|
| `adler2@2.0.1` | 0BSD OR MIT OR Apache-2.0 | LICENSE-0BSD, LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/oyvindln/adler2 |
| `aho-corasick@1.1.5` | Unlicense OR MIT | COPYING, LICENSE-MIT | Cargo 包内 | https://github.com/BurntSushi/aho-corasick |
| `alloc-no-stdlib@3.0.0` | BSD-3-Clause | LICENSE | Cargo 包内 | https://github.com/dropbox/rust-alloc-no-stdlib |
| `alloc-stdlib@0.3.0` | BSD-3-Clause | LICENSE | 上游仓库/标准许可正文（scripts/licenses/manual/rust） | https://github.com/dropbox/rust-alloc-no-stdlib |
| `anyhow@1.0.105` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/anyhow |
| `atomic-waker@1.1.2` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT, LICENSE-THIRD-PARTY | Cargo 包内 | https://github.com/smol-rs/atomic-waker |
| `autocfg@1.5.2` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/cuviper/autocfg |
| `base64@0.22.1` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/marshallpierce/rust-base64 |
| `base64@0.23.1` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/marshallpierce/rust-base64 |
| `bit-set@0.11.1` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/contain-rs/bit-vec |
| `bit-vec@0.10.2` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/contain-rs/bit-vec |
| `bitflags@2.13.2` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/bitflags/bitflags |
| `block-buffer@0.10.4` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/utils |
| `block-buffer@0.12.3` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/utils |
| `brotli@9.1.6` | BSD-3-Clause AND MIT | LICENSE.BSD-3-Clause, LICENSE.MIT | Cargo 包内 | https://github.com/dropbox/rust-brotli |
| `brotli-decompressor@6.4.2` | BSD-3-Clause/MIT | LICENSE | Cargo 包内 | https://github.com/dropbox/rust-brotli-decompressor |
| `bytemuck@1.25.2` | Zlib OR Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT, LICENSE-ZLIB | Cargo 包内 | https://github.com/Lokathor/bytemuck |
| `byteorder@1.5.1` | Unlicense OR MIT | COPYING, LICENSE-MIT | Cargo 包内 | https://github.com/BurntSushi/byteorder |
| `byteorder-lite@0.1.0` | Unlicense OR MIT | LICENSE-MIT | Cargo 包内 | https://github.com/image-rs/byteorder-lite |
| `bytes@1.12.2` | MIT | LICENSE | Cargo 包内 | https://github.com/tokio-rs/bytes |
| `camino@1.2.6` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/camino-rs/camino |
| `cargo-platform@0.3.5` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/cargo |
| `cargo_metadata@0.23.1` | MIT | LICENSE-MIT | Cargo 包内 | https://github.com/oli-obk/cargo_metadata |
| `cargo_toml@1.0.1` | Apache-2.0 OR MIT | LICENSE | Cargo 包内 | https://gitlab.com/lib.rs/cargo_toml |
| `cc@1.16.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/cc-rs |
| `cfb@0.14.0` | MIT | LICENSE | Cargo 包内 | https://github.com/mdsteele/rust-cfb |
| `cfg-if@1.0.5` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/cfg-if |
| `const-oid@0.10.3` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/formats |
| `cookie@0.18.4` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/SergioBenitez/cookie-rs |
| `cpufeatures@0.2.17` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/utils |
| `cpufeatures@0.3.2` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/utils |
| `crc32fast@1.5.6` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/srijs/rust-crc32fast |
| `crossbeam-channel@0.5.17` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT, LICENSE-THIRD-PARTY | Cargo 包内 | https://github.com/crossbeam-rs/crossbeam |
| `crossbeam-utils@0.8.23` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/crossbeam-rs/crossbeam |
| `crypto-common@0.1.7` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/traits |
| `crypto-common@0.2.2` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/traits |
| `cssparser@0.38.0` | MPL-2.0 | LICENSE | Cargo 包内 | https://github.com/servo/rust-cssparser |
| `cssparser-macros@0.7.1` | MPL-2.0 | LICENSE | Cargo 包内 | https://github.com/servo/rust-cssparser |
| `ctor@1.0.15` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/mmastrac/linktime |
| `darling@0.24.1` | MIT | LICENSE | Cargo 包内 | https://github.com/TedDriggs/darling |
| `darling_core@0.24.1` | MIT | LICENSE | Cargo 包内 | https://github.com/TedDriggs/darling |
| `darling_macro@0.24.1` | MIT | LICENSE | Cargo 包内 | https://github.com/TedDriggs/darling |
| `data-encoding@2.11.1` | MIT | LICENSE | Cargo 包内 | https://github.com/ia0/data-encoding |
| `deranged@0.5.9` | MIT OR Apache-2.0 | LICENSE-Apache, LICENSE-MIT | Cargo 包内 | https://github.com/jhpratt/deranged |
| `derive_more@2.1.1` | MIT | LICENSE | Cargo 包内 | https://github.com/JelteF/derive_more |
| `derive_more-impl@2.1.1` | MIT | LICENSE | Cargo 包内 | https://github.com/JelteF/derive_more |
| `digest@0.10.7` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/traits |
| `digest@0.11.3` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/traits |
| `dirs@7.0.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://codeberg.org/dirs/dirs-rs |
| `dirs-sys@0.5.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dirs-dev/dirs-sys-rs |
| `displaydoc@0.2.7` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/yaahc/displaydoc |
| `dom_query@0.30.1` | MIT | LICENSE | Cargo 包内 | https://github.com/niklak/dom_query |
| `dpi@0.1.2` | Apache-2.0 AND MIT | LICENSE, LICENSE-LIBM-MIT | Cargo 包内 | https://github.com/rust-windowing/winit |
| `dtoa@1.0.11` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/dtoa |
| `dtoa-short@0.3.5` | MPL-2.0 | LICENSE | Cargo 包内 | https://github.com/upsuper/dtoa-short |
| `dunce@1.0.5` | CC0-1.0 OR MIT-0 OR Apache-2.0 | LICENSE | Cargo 包内 | https://gitlab.com/kornelski/dunce |
| `dyn-clone@1.0.20` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/dyn-clone |
| `embed-resource@3.0.12` | MIT | LICENSE | Cargo 包内 | https://github.com/nabijaczleweli/rust-embed-resource |
| `equivalent@1.0.3` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/indexmap-rs/equivalent |
| `erased-serde@0.4.12` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/erased-serde |
| `fastrand@2.5.0` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/smol-rs/fastrand |
| `fdeflate@0.3.7` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/image-rs/fdeflate |
| `find-msvc-tools@0.1.18` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/cc-rs |
| `flate2@1.1.11` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/flate2-rs |
| `fnv@1.0.7` | Apache-2.0 / MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/rust-fnv |
| `foldhash@0.2.0` | Zlib | LICENSE | Cargo 包内 | https://github.com/orlp/foldhash |
| `form_urlencoded@1.2.3` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/rust-url |
| `futures-channel@0.3.34` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/futures-rs |
| `futures-core@0.3.34` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/futures-rs |
| `futures-io@0.3.34` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/futures-rs |
| `futures-macro@0.3.34` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/futures-rs |
| `futures-sink@0.3.34` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/futures-rs |
| `futures-task@0.3.34` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/futures-rs |
| `futures-util@0.3.34` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/futures-rs |
| `generic-array@0.14.7` | MIT | LICENSE | Cargo 包内 | https://github.com/fizyk20/generic-array.git |
| `getrandom@0.3.4` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-random/getrandom |
| `getrandom@0.4.4` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-random/getrandom |
| `glob@0.3.4` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/glob |
| `hashbrown@0.17.2` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/hashbrown |
| `heck@0.5.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/withoutboats/heck |
| `html5ever@0.40.1` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/html5ever |
| `http@1.6.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/hyperium/http |
| `http-body@1.1.0` | MIT | LICENSE | Cargo 包内 | https://github.com/hyperium/http-body |
| `http-body-util@0.1.5` | MIT | LICENSE | Cargo 包内 | https://github.com/hyperium/http-body |
| `httparse@1.10.1` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/seanmonstar/httparse |
| `hybrid-array@0.4.16` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/hybrid-array |
| `hyper@1.13.1` | MIT | LICENSE | Cargo 包内 | https://github.com/hyperium/hyper |
| `hyper-util@0.1.22` | MIT | LICENSE | Cargo 包内 | https://github.com/hyperium/hyper-util |
| `ico@0.6.0` | MIT | LICENSE | Cargo 包内 | https://github.com/mdsteele/rust-ico |
| `icu_collections@2.4.0` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `icu_locale_core@2.4.0` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `icu_normalizer@2.4.0` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `icu_normalizer_data@2.4.0` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `icu_properties@2.4.0` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `icu_properties_data@2.4.0` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `icu_provider@2.4.0` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `ident_case@1.0.1` | MIT/Apache-2.0 | LICENSE | Cargo 包内 | https://github.com/TedDriggs/ident_case |
| `idna@1.1.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/rust-url/ |
| `idna_adapter@1.2.2` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/hsivonen/idna_adapter |
| `image@0.25.10` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/image-rs/image |
| `indexmap@2.15.0` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/indexmap-rs/indexmap |
| `infer@0.22.0` | MIT | LICENSE | Cargo 包内 | https://github.com/bojand/infer |
| `ipnet@2.12.3` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/krisprice/ipnet |
| `itoa@1.0.19` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/itoa |
| `json-patch@5.0.0` | MIT/Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/idubrov/json-patch |
| `jsonptr@0.8.2` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/chanced/jsonptr |
| `keyboard-types@0.8.3` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-windowing/keyboard-types |
| `libc@0.2.192` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/libc |
| `litemap@0.8.3` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `lock_api@0.4.14` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/Amanieu/parking_lot |
| `log@0.4.35` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/log |
| `markup5ever@0.40.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/html5ever |
| `memchr@2.8.4` | Unlicense OR MIT | COPYING, LICENSE-MIT | Cargo 包内 | https://github.com/BurntSushi/memchr |
| `mime@0.3.18` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/hyperium/mime |
| `miniz_oxide@0.8.9` | MIT OR Zlib OR Apache-2.0 | LICENSE, LICENSE-APACHE.md, LICENSE-MIT.md, LICENSE-ZLIB.md | Cargo 包内 | https://github.com/Frommi/miniz_oxide/tree/master/miniz_oxide |
| `miniz_oxide@0.9.1` | MIT OR Zlib OR Apache-2.0 | LICENSE, LICENSE-APACHE.md, LICENSE-MIT.md, LICENSE-ZLIB.md | Cargo 包内 | https://github.com/Frommi/miniz_oxide/tree/master/miniz_oxide |
| `mio@1.2.6` | MIT | LICENSE | Cargo 包内 | https://github.com/tokio-rs/mio |
| `moxcms@0.8.2` | BSD-3-Clause OR Apache-2.0 | LICENSE-APACHE.md, LICENSE.md | Cargo 包内 | https://github.com/awxkee/moxcms.git |
| `muda@0.22.3` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT, LICENSE.spdx | Cargo 包内 | https://github.com/tauri-apps/muda |
| `new_debug_unreachable@1.0.6` | MIT | LICENSE-MIT | Cargo 包内 | https://github.com/mbrubeck/rust-debug-unreachable |
| `num-conv@0.2.2` | MIT OR Apache-2.0 | LICENSE-Apache, LICENSE-MIT | Cargo 包内 | https://github.com/jhpratt/num-conv |
| `num-traits@0.2.19` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-num/num-traits |
| `option-ext@0.2.0` | MPL-2.0 | LICENSE.txt | Cargo 包内 | https://github.com/soc/option-ext.git |
| `parking_lot@0.12.5` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/Amanieu/parking_lot |
| `parking_lot_core@0.9.12` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/Amanieu/parking_lot |
| `percent-encoding@2.3.2` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/rust-url/ |
| `phf@0.14.0` | MIT | LICENSE | Cargo 包内 | https://github.com/rust-phf/rust-phf |
| `phf_codegen@0.14.0` | MIT | LICENSE | Cargo 包内 | https://github.com/rust-phf/rust-phf |
| `phf_generator@0.14.0` | MIT | LICENSE | Cargo 包内 | https://github.com/rust-phf/rust-phf |
| `phf_macros@0.14.0` | MIT | LICENSE | Cargo 包内 | https://github.com/rust-phf/rust-phf |
| `phf_shared@0.14.0` | MIT | LICENSE | Cargo 包内 | https://github.com/rust-phf/rust-phf |
| `pin-project-lite@0.2.19` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/taiki-e/pin-project-lite |
| `plist@1.11.0` | MIT | LICENCE | Cargo 包内 | https://github.com/ebarnard/rust-plist/ |
| `png@0.18.1` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/image-rs/image-png |
| `potential_utf@0.1.6` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `powerfmt@0.2.1` | MIT OR Apache-2.0 | LICENSE-Apache, LICENSE-MIT | Cargo 包内 | https://github.com/jhpratt/powerfmt |
| `ppv-lite86@0.2.21` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/cryptocorrosion/cryptocorrosion |
| `precomputed-hash@0.1.1` | MIT | LICENSE | Cargo 包内 | https://github.com/emilio/precomputed-hash |
| `proc-macro2@1.0.112` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/proc-macro2 |
| `pxfm@0.2.4` | BSD-3-Clause OR Apache-2.0 | LICENSE-APACHE.md, LICENSE.md | Cargo 包内 | https://github.com/awxkee/pxfm |
| `quick-xml@0.42.0` | MIT | LICENSE-MIT.md | Cargo 包内 | https://github.com/tafia/quick-xml |
| `quote@1.0.47` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/quote |
| `rand@0.9.5` | MIT OR Apache-2.0 | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-random/rand |
| `rand_chacha@0.9.0` | MIT OR Apache-2.0 | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-random/rand |
| `rand_core@0.9.5` | MIT OR Apache-2.0 | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-random/rand |
| `raw-window-handle@0.6.2` | MIT OR Apache-2.0 OR Zlib | LICENSE-APACHE.md, LICENSE-MIT.md, LICENSE-ZLIB.md | Cargo 包内 | https://github.com/rust-windowing/raw-window-handle |
| `regex@1.13.2` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/regex |
| `regex-automata@0.4.19` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/regex |
| `regex-syntax@0.8.12` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/regex |
| `reqwest@0.12.28` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/seanmonstar/reqwest |
| `rustc-hash@2.1.5` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/rustc-hash |
| `rustc_version@0.4.1` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/djc/rustc-version-rs |
| `ryu@1.0.23` | Apache-2.0 OR BSL-1.0 | LICENSE-APACHE, LICENSE-BOOST | Cargo 包内 | https://github.com/dtolnay/ryu |
| `same-file@1.0.6` | Unlicense/MIT | COPYING, LICENSE-MIT | Cargo 包内 | https://github.com/BurntSushi/same-file |
| `schemars@0.8.22` | MIT | LICENSE | Cargo 包内 | https://github.com/GREsau/schemars |
| `schemars_derive@0.8.22` | MIT | LICENSE | Cargo 包内 | https://github.com/GREsau/schemars |
| `scopeguard@1.2.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/bluss/scopeguard |
| `selectors@0.41.0` | MPL-2.0 | LICENSE | 上游仓库/标准许可正文（scripts/licenses/manual/rust） | https://github.com/servo/stylo |
| `semver@1.0.28` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/semver |
| `serde@1.0.230` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/serde-rs/serde |
| `serde-untagged@0.1.9` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/serde-untagged |
| `serde_core@1.0.230` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/serde-rs/serde |
| `serde_derive@1.0.230` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/serde-rs/serde |
| `serde_derive_internals@0.29.1` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/serde-rs/serde |
| `serde_json@1.0.157` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/serde-rs/json |
| `serde_repr@0.1.21` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/serde-repr |
| `serde_spanned@1.1.3` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/toml-rs/toml |
| `serde_urlencoded@0.7.1` | MIT/Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/nox/serde_urlencoded |
| `serde_with@3.25.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/jonasbb/serde_with/ |
| `serde_with_macros@3.25.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/jonasbb/serde_with/ |
| `serialize-to-javascript@0.1.2` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/chippers/serialize-to-javascript |
| `serialize-to-javascript-impl@0.1.2` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/chippers/serialize-to-javascript |
| `servo_arc@0.5.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/stylo |
| `sha1@0.10.7` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/hashes |
| `sha2@0.11.3` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/RustCrypto/hashes |
| `shlex@2.0.1` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/comex/rust-shlex |
| `simd-adler32@0.3.10` | MIT | LICENSE.md | Cargo 包内 | https://github.com/mcountryman/simd-adler32 |
| `siphasher@1.0.6` | MIT OR Apache-2.0 | COPYING, LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/jedisct1/rust-siphash |
| `slab@0.4.12` | MIT | LICENSE | Cargo 包内 | https://github.com/tokio-rs/slab |
| `smallvec@1.16.7` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/smallvec/smallvec |
| `socket2@0.6.7` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/rust-lang/socket2 |
| `stable_deref_trait@1.2.1` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/storyyeller/stable_deref_trait |
| `static_vcruntime@3.0.0` | MIT OR Apache-2.0 OR Zlib | LICENSE, LICENSE-APACHE, LICENSE-MIT, LICENSE-ZLIB | Cargo 包内 | https://github.com/ChrisDenton/static_vcruntime |
| `string_cache@0.11.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/string-cache |
| `string_cache_codegen@0.11.2` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/string-cache |
| `strsim@0.11.1` | MIT | LICENSE | Cargo 包内 | https://github.com/rapidfuzz/strsim-rs |
| `syn@2.0.119` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/syn |
| `syn@3.0.10` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/syn |
| `sync_wrapper@1.0.3` | Apache-2.0 | LICENSE | Cargo 包内 | https://github.com/Actyx/sync_wrapper |
| `synstructure@0.14.0` | MIT | LICENSE | Cargo 包内 | https://github.com/mystor/synstructure |
| `tao@0.38.0` | Apache-2.0 | LICENSE, LICENSE.spdx | Cargo 包内 | https://github.com/tauri-apps/tao |
| `tauri@2.13.1` | Apache-2.0 OR MIT | LICENSE-APACHE-2.0, LICENSE-MIT | Cargo 包内 | https://github.com/tauri-apps/tauri |
| `tauri-build@2.8.1` | Apache-2.0 OR MIT | LICENSE-APACHE-2.0, LICENSE-MIT | Cargo 包内 | https://github.com/tauri-apps/tauri |
| `tauri-codegen@2.8.1` | Apache-2.0 OR MIT | LICENSE-APACHE-2.0, LICENSE-MIT | Cargo 包内 | https://github.com/tauri-apps/tauri |
| `tauri-macros@2.8.1` | Apache-2.0 OR MIT | LICENSE-APACHE-2.0, LICENSE-MIT | Cargo 包内 | https://github.com/tauri-apps/tauri |
| `tauri-plugin-single-instance@2.5.5` | Apache-2.0 OR MIT | LICENSE.spdx, LICENSE_APACHE-2.0, LICENSE_MIT | Cargo 包内 | https://github.com/tauri-apps/plugins-workspace |
| `tauri-runtime@2.13.1` | Apache-2.0 OR MIT | LICENSE-APACHE-2.0, LICENSE-MIT | Cargo 包内 | https://github.com/tauri-apps/tauri |
| `tauri-runtime-wry@2.14.0` | Apache-2.0 OR MIT | LICENSE-APACHE-2.0, LICENSE-MIT | Cargo 包内 | https://github.com/tauri-apps/tauri |
| `tauri-utils@2.11.1` | Apache-2.0 OR MIT | LICENSE-APACHE-2.0, LICENSE-MIT | Cargo 包内 | https://github.com/tauri-apps/tauri |
| `tauri-winres@0.3.7` | MIT | LICENSE | Cargo 包内 | https://github.com/tauri-apps/winres |
| `tauri-winrt-notification@0.7.3` | MIT OR Apache-2.0 | LICENSE.spdx, LICENSE_APACHE-2.0, LICENSE_MIT | Cargo 包内 | https://github.com/tauri-apps/winrt-notification |
| `tendril@0.5.1` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/html5ever |
| `thiserror@2.0.24` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/thiserror |
| `thiserror-impl@2.0.24` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/thiserror |
| `time@0.3.55` | MIT OR Apache-2.0 | LICENSE-Apache, LICENSE-MIT | Cargo 包内 | https://github.com/time-rs/time |
| `time-core@0.1.9` | MIT OR Apache-2.0 | LICENSE-Apache, LICENSE-MIT | Cargo 包内 | https://github.com/time-rs/time |
| `time-macros@0.2.32` | MIT OR Apache-2.0 | LICENSE-Apache, LICENSE-MIT | Cargo 包内 | https://github.com/time-rs/time |
| `tinystr@0.8.5` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `tokio@1.55.0` | MIT | LICENSE | Cargo 包内 | https://github.com/tokio-rs/tokio |
| `tokio-macros@2.7.2` | MIT | LICENSE | Cargo 包内 | https://github.com/tokio-rs/tokio |
| `tokio-tungstenite@0.26.2` | MIT | LICENSE | Cargo 包内 | https://github.com/snapview/tokio-tungstenite |
| `toml@1.2.3+spec-1.1.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/toml-rs/toml |
| `toml_datetime@1.1.3+spec-1.1.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/toml-rs/toml |
| `toml_parser@1.1.7+spec-1.1.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/toml-rs/toml |
| `toml_writer@1.2.0+spec-1.1.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/toml-rs/toml |
| `tower@0.5.3` | MIT | LICENSE | Cargo 包内 | https://github.com/tower-rs/tower |
| `tower-http@0.6.11` | MIT | LICENSE | Cargo 包内 | https://github.com/tower-rs/tower-http |
| `tower-layer@0.3.3` | MIT | LICENSE | Cargo 包内 | https://github.com/tower-rs/tower |
| `tower-service@0.3.3` | MIT | LICENSE | Cargo 包内 | https://github.com/tower-rs/tower |
| `tracing@0.1.45` | MIT | LICENSE | Cargo 包内 | https://github.com/tokio-rs/tracing |
| `tracing-attributes@0.1.32` | MIT | LICENSE | Cargo 包内 | https://github.com/tokio-rs/tracing |
| `tracing-core@0.1.37` | MIT | LICENSE | Cargo 包内 | https://github.com/tokio-rs/tracing |
| `tray-icon@0.27.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT, LICENSE.spdx | Cargo 包内 | https://github.com/tauri-apps/tray-icon |
| `try-lock@0.2.5` | MIT | LICENSE | Cargo 包内 | https://github.com/seanmonstar/try-lock |
| `tungstenite@0.26.2` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/snapview/tungstenite-rs |
| `typeid@1.0.3` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/typeid |
| `typenum@1.20.1` | MIT OR Apache-2.0 | LICENSE, LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/paholg/typenum |
| `unicode-ident@1.0.27` | (MIT OR Apache-2.0) AND Unicode-3.0 | LICENSE-APACHE, LICENSE-MIT, LICENSE-UNICODE | Cargo 包内 | https://github.com/dtolnay/unicode-ident |
| `unicode-segmentation@1.14.0` | MIT OR Apache-2.0 | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/unicode-rs/unicode-segmentation |
| `url@2.5.9` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/rust-url |
| `urlpattern@0.6.0` | MIT | LICENSE | Cargo 包内 | https://github.com/denoland/rust-urlpattern |
| `utf-8@0.7.6` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/SimonSapin/rust-utf8 |
| `utf8_iter@1.1.0` | Apache-2.0 OR MIT | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/hsivonen/utf8_iter |
| `utf_types@1.0.0` | Apache-2.0 OR MIT | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/hsivonen/utf_types |
| `uuid@1.30.0` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/uuid-rs/uuid |
| `version_check@0.9.5` | MIT/Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/SergioBenitez/version_check |
| `vswhom@0.1.0` | MIT | LICENSE | Cargo 包内 | https://github.com/nabijaczleweli/vswhom.rs |
| `vswhom-sys@0.1.3` | MIT | LICENSE | Cargo 包内 | https://github.com/nabijaczleweli/vswhom-sys.rs |
| `walkdir@2.5.1` | Unlicense/MIT | COPYING, LICENSE-MIT | Cargo 包内 | https://github.com/BurntSushi/walkdir |
| `want@0.3.2` | MIT | LICENSE | Cargo 包内 | https://github.com/seanmonstar/want |
| `web-time@1.1.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/daxpedda/web-time |
| `web_atoms@0.3.0` | MIT OR Apache-2.0 | LICENSE-APACHE, LICENSE-MIT | Cargo 包内 | https://github.com/servo/html5ever |
| `webview2-com@0.39.1` | MIT | LICENSE | 上游仓库/标准许可正文（scripts/licenses/manual/rust） | https://github.com/wravery/webview2-rs |
| `webview2-com-macros@0.8.1` | MIT | LICENSE | 上游仓库/标准许可正文（scripts/licenses/manual/rust） | https://github.com/wravery/webview2-rs |
| `webview2-com-sys@0.39.1` | MIT | LICENSE | 上游仓库/标准许可正文（scripts/licenses/manual/rust） | https://github.com/wravery/webview2-rs |
| `winapi-util@0.1.11` | Unlicense OR MIT | COPYING, LICENSE-MIT | Cargo 包内 | https://github.com/BurntSushi/winapi-util |
| `window-vibrancy@0.8.1` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT, LICENSE.spdx | Cargo 包内 | https://github.com/tauri-apps/tauri-plugin-vibrancy |
| `windows@0.61.3` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows@0.62.2` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-collections@0.2.0` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-collections@0.3.2` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-core@0.61.2` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-core@0.62.2` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-future@0.2.1` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-future@0.3.2` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-implement@0.60.2` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-interface@0.59.3` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-link@0.1.3` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-link@0.101.0` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-link@0.2.1` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-numerics@0.2.0` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-numerics@0.3.1` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-result@0.3.4` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-result@0.4.1` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-strings@0.4.2` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-strings@0.5.1` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-sys@0.101.0` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-sys@0.59.0` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-sys@0.61.2` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-targets@0.52.6` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-threading@0.1.0` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-threading@0.2.1` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows-version@0.1.7` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `windows_x86_64_msvc@0.52.6` | MIT OR Apache-2.0 | license-apache-2.0, license-mit | Cargo 包内 | https://github.com/microsoft/windows-rs |
| `winnow@1.0.5` | MIT | LICENSE-MIT | Cargo 包内 | https://github.com/winnow-rs/winnow |
| `winreg@0.56.0` | MIT | LICENSE | Cargo 包内 | https://github.com/gentoo90/winreg-rs |
| `writeable@0.6.4` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `wry@0.58.2` | Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-MIT, LICENSE.spdx | Cargo 包内 | https://github.com/tauri-apps/wry |
| `yoke@0.8.4` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `yoke-derive@0.8.4` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `zerocopy@0.8.66` | BSD-2-Clause OR Apache-2.0 OR MIT | LICENSE-APACHE, LICENSE-BSD, LICENSE-MIT | Cargo 包内 | https://github.com/google/zerocopy |
| `zerofrom@0.1.8` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `zerofrom-derive@0.1.8` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `zerotrie@0.2.5` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `zerovec@0.11.9` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `zerovec-derive@0.11.7` | Unicode-3.0 | LICENSE | Cargo 包内 | https://github.com/unicode-org/icu4x |
| `zlib-rs@0.6.10` | Zlib | LICENSE | Cargo 包内 | https://github.com/trifectatechfoundation/zlib-rs |
| `zmij@1.0.23` | MIT | LICENSE-MIT | Cargo 包内 | https://github.com/dtolnay/zmij |
