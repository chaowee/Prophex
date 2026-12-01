# npm 依赖全量清单（机器生成）

> 由 `scripts/licenses/scan-npm-licenses.mjs` 从本仓实际安装树 `node_modules/.pnpm/` 枚举生成。
> 每行写的是**安装树里那个包自己的 `package.json`** 的 `name` / `version` / `license` 字段，不是推断。
> `license` 字段是自由文本，不保证是 SPDX 表达式；"包内无许可文件"的那几行里，
> `react-remove-scroll-bar` 的文本是上游补拉的（见 `THIRD_PARTY_NOTICES.md`）。

- 安装总数（去重后 name@version）：702
- 运行时闭包（从 `apps/web/package.json` 的 dependencies 出发沿 `dependencies` 边遍历）：154
- 直接依赖（dependencies + devDependencies）：34
- 落文本范围：运行时闭包 + 全部直接依赖；包内许可文件已逐字复制到本目录对应子目录。
- dev 传递依赖只进本清单、不落文本：它们是构建/测试工具链，不随任何分发出仓。

| 包@版本 | license 字段 | 在运行时闭包 | 是直接依赖 | 许可文件（包内） |
|---|---|---|---|---|
| @alloc/quick-lru@5.2.0 | MIT |  |  | license |
| @alloc/quick-lru@5.3.0 | MIT |  |  | license |
| @asamuzakjp/css-color@3.2.0 | MIT |  |  | LICENSE |
| @babel/code-frame@7.29.7 | MIT |  |  | LICENSE |
| @babel/compat-data@7.29.7 | MIT |  |  | LICENSE |
| @babel/core@7.29.16 | MIT |  |  | LICENSE |
| @babel/core@7.29.7 | MIT |  |  | LICENSE |
| @babel/generator@7.29.16 | MIT |  |  | LICENSE |
| @babel/generator@7.29.7 | MIT |  |  | LICENSE |
| @babel/helper-compilation-targets@7.29.13 | MIT |  |  | LICENSE |
| @babel/helper-compilation-targets@7.29.7 | MIT |  |  | LICENSE |
| @babel/helper-globals@7.29.7 | MIT |  |  | LICENSE |
| @babel/helper-module-imports@7.29.7 | MIT |  |  | LICENSE |
| @babel/helper-module-transforms@7.29.16 | MIT |  |  | LICENSE |
| @babel/helper-module-transforms@7.29.7 | MIT |  |  | LICENSE |
| @babel/helper-plugin-utils@7.29.7 | MIT |  |  | LICENSE |
| @babel/helper-string-parser@7.29.15 | MIT |  |  | LICENSE |
| @babel/helper-string-parser@7.29.7 | MIT |  |  | LICENSE |
| @babel/helper-validator-identifier@7.29.7 | MIT |  |  | LICENSE |
| @babel/helper-validator-option@7.29.7 | MIT |  |  | LICENSE |
| @babel/helpers@7.29.16 | MIT |  |  | LICENSE |
| @babel/helpers@7.29.7 | MIT |  |  | LICENSE |
| @babel/parser@7.29.15 | MIT |  |  | LICENSE |
| @babel/parser@7.29.7 | MIT |  |  | LICENSE |
| @babel/plugin-transform-react-jsx-self@7.29.7 | MIT |  |  | LICENSE |
| @babel/plugin-transform-react-jsx-source@7.29.7 | MIT |  |  | LICENSE |
| @babel/runtime@7.29.16 | MIT |  |  | LICENSE |
| @babel/runtime@7.29.7 | MIT |  |  | LICENSE |
| @babel/template@7.29.7 | MIT |  |  | LICENSE |
| @babel/traverse@7.29.16 | MIT |  |  | LICENSE |
| @babel/traverse@7.29.7 | MIT |  |  | LICENSE |
| @babel/types@7.29.15 | MIT |  |  | LICENSE |
| @babel/types@7.29.7 | MIT |  |  | LICENSE |
| @csstools/color-helpers@5.1.0 | MIT-0 |  |  | LICENSE.md |
| @csstools/css-calc@2.1.4 | MIT |  |  | LICENSE.md |
| @csstools/css-color-parser@3.1.0 | MIT |  |  | LICENSE.md |
| @csstools/css-parser-algorithms@3.0.5 | MIT |  |  | LICENSE.md |
| @csstools/css-tokenizer@3.0.4 | MIT |  |  | LICENSE.md |
| @esbuild/win32-x64@0.25.12 | MIT |  |  | （包内无许可文件） |
| @eslint-community/eslint-utils@4.10.1 | MIT |  |  | LICENSE |
| @eslint-community/eslint-utils@4.9.1 | MIT |  |  | LICENSE |
| @eslint-community/regexpp@4.12.2 | MIT |  |  | LICENSE |
| @eslint-community/regexpp@4.12.4 | MIT |  |  | LICENSE |
| @eslint/config-array@0.21.2 | Apache-2.0 |  |  | LICENSE |
| @eslint/config-helpers@0.4.2 | Apache-2.0 |  |  | LICENSE |
| @eslint/core@0.17.0 | Apache-2.0 |  |  | LICENSE |
| @eslint/eslintrc@3.3.5 | MIT |  |  | LICENSE |
| @eslint/eslintrc@3.3.7 | MIT |  |  | LICENSE |
| @eslint/js@9.39.4 | MIT |  | 是 | LICENSE |
| @eslint/js@9.39.5 | MIT |  | 是 | LICENSE |
| @eslint/object-schema@2.1.7 | Apache-2.0 |  |  | LICENSE |
| @eslint/plugin-kit@0.4.1 | Apache-2.0 |  |  | LICENSE |
| @floating-ui/core@1.7.5 | MIT | 是 |  | LICENSE |
| @floating-ui/core@1.8.0 | MIT |  |  | LICENSE |
| @floating-ui/dom@1.7.6 | MIT | 是 |  | LICENSE |
| @floating-ui/dom@1.8.0 | MIT |  |  | LICENSE |
| @floating-ui/react-dom@2.1.8 | MIT | 是 |  | LICENSE |
| @floating-ui/react-dom@2.1.9 | MIT |  |  | LICENSE |
| @floating-ui/utils@0.2.11 | MIT | 是 |  | LICENSE |
| @floating-ui/utils@0.2.12 | MIT |  |  | LICENSE |
| @fontsource-variable/geist@5.3.0 | OFL-1.1 | 是 | 是 | LICENSE |
| @fontsource-variable/geist-mono@5.3.0 | OFL-1.1 | 是 | 是 | LICENSE |
| @fontsource-variable/noto-sans-sc@5.3.1 | OFL-1.1 | 是 | 是 | LICENSE |
| @humanfs/core@0.19.2 | Apache-2.0 |  |  | LICENSE |
| @humanfs/node@0.16.8 | Apache-2.0 |  |  | LICENSE |
| @humanfs/types@0.15.0 | Apache-2.0 |  |  | （包内无许可文件） |
| @humanwhocodes/module-importer@1.0.1 | Apache-2.0 |  |  | LICENSE |
| @humanwhocodes/retry@0.4.3 | Apache-2.0 |  |  | LICENSE |
| @isaacs/nonrecursive-glob-match@1.1.0 | BlueOak-1.0.0 |  |  | LICENSE.md |
| @jridgewell/gen-mapping@0.3.13 | MIT |  |  | LICENSE |
| @jridgewell/remapping@2.3.5 | MIT |  |  | LICENSE |
| @jridgewell/resolve-uri@3.1.2 | MIT |  |  | LICENSE |
| @jridgewell/resolve-uri@3.1.3 | MIT |  |  | LICENSE |
| @jridgewell/sourcemap-codec@1.5.5 | MIT |  |  | LICENSE |
| @jridgewell/sourcemap-codec@1.6.0 | MIT |  |  | LICENSE |
| @jridgewell/trace-mapping@0.3.31 | MIT |  |  | LICENSE |
| @nodelib/fs.scandir@2.1.5 | MIT |  |  | LICENSE |
| @nodelib/fs.stat@2.0.5 | MIT |  |  | LICENSE |
| @nodelib/fs.walk@1.2.8 | MIT |  |  | LICENSE |
| @radix-ui/number@1.1.2 | MIT | 是 |  | LICENSE |
| @radix-ui/number@1.1.3 | MIT |  |  | LICENSE |
| @radix-ui/primitive@1.1.4 | MIT | 是 |  | LICENSE |
| @radix-ui/primitive@1.2.0 | MIT |  |  | LICENSE |
| @radix-ui/react-arrow@1.1.17 | MIT |  |  | LICENSE |
| @radix-ui/react-arrow@1.1.9 | MIT | 是 |  | LICENSE |
| @radix-ui/react-collection@1.1.9 | MIT | 是 |  | LICENSE |
| @radix-ui/react-collection@1.2.0 | MIT |  |  | LICENSE |
| @radix-ui/react-compose-refs@1.1.3 | MIT | 是 |  | LICENSE |
| @radix-ui/react-compose-refs@1.1.5 | MIT |  |  | LICENSE |
| @radix-ui/react-context@1.1.4 | MIT | 是 |  | LICENSE |
| @radix-ui/react-context@1.3.0 | MIT |  |  | LICENSE |
| @radix-ui/react-dialog@1.1.16 | MIT | 是 | 是 | LICENSE |
| @radix-ui/react-dialog@1.3.1 | MIT |  | 是 | LICENSE |
| @radix-ui/react-direction@1.1.2 | MIT | 是 |  | LICENSE |
| @radix-ui/react-direction@1.2.0 | MIT |  |  | LICENSE |
| @radix-ui/react-dismissable-layer@1.1.12 | MIT | 是 |  | LICENSE |
| @radix-ui/react-dismissable-layer@1.2.1 | MIT |  |  | LICENSE |
| @radix-ui/react-focus-guards@1.1.4 | MIT | 是 |  | LICENSE |
| @radix-ui/react-focus-guards@1.2.0 | MIT |  |  | LICENSE |
| @radix-ui/react-focus-scope@1.1.9 | MIT | 是 |  | LICENSE |
| @radix-ui/react-focus-scope@1.3.1 | MIT |  |  | LICENSE |
| @radix-ui/react-id@1.1.2 | MIT | 是 |  | LICENSE |
| @radix-ui/react-id@1.1.4 | MIT |  |  | LICENSE |
| @radix-ui/react-popper@1.3.0 | MIT | 是 |  | LICENSE |
| @radix-ui/react-popper@1.4.0 | MIT |  |  | LICENSE |
| @radix-ui/react-portal@1.1.11 | MIT | 是 |  | LICENSE |
| @radix-ui/react-portal@1.2.0 | MIT |  |  | LICENSE |
| @radix-ui/react-presence@1.1.11 | MIT |  |  | LICENSE |
| @radix-ui/react-presence@1.1.6 | MIT | 是 |  | LICENSE |
| @radix-ui/react-primitive@2.1.5 | MIT | 是 |  | LICENSE |
| @radix-ui/react-primitive@2.2.0 | MIT |  |  | LICENSE |
| @radix-ui/react-select@2.3.0 | MIT | 是 | 是 | LICENSE |
| @radix-ui/react-select@2.4.1 | MIT |  | 是 | LICENSE |
| @radix-ui/react-slot@1.2.5 | MIT | 是 |  | LICENSE |
| @radix-ui/react-slot@1.5.0 | MIT |  |  | LICENSE |
| @radix-ui/react-use-callback-ref@1.1.2 | MIT | 是 |  | LICENSE |
| @radix-ui/react-use-callback-ref@1.1.5 | MIT |  |  | LICENSE |
| @radix-ui/react-use-controllable-state@1.2.3 | MIT | 是 |  | LICENSE |
| @radix-ui/react-use-controllable-state@1.3.0 | MIT |  |  | LICENSE |
| @radix-ui/react-use-effect-event@0.0.3 | MIT | 是 |  | LICENSE |
| @radix-ui/react-use-effect-event@0.0.5 | MIT |  |  | LICENSE |
| @radix-ui/react-use-escape-keydown@1.1.2 | MIT | 是 |  | LICENSE |
| @radix-ui/react-use-layout-effect@1.1.2 | MIT | 是 |  | LICENSE |
| @radix-ui/react-use-layout-effect@1.1.4 | MIT |  |  | LICENSE |
| @radix-ui/react-use-previous@1.1.2 | MIT | 是 |  | LICENSE |
| @radix-ui/react-use-rect@1.1.2 | MIT | 是 |  | LICENSE |
| @radix-ui/react-use-rect@1.1.4 | MIT |  |  | LICENSE |
| @radix-ui/react-use-size@1.1.2 | MIT | 是 |  | LICENSE |
| @radix-ui/react-use-size@1.1.5 | MIT |  |  | LICENSE |
| @radix-ui/react-visually-hidden@1.2.13 | MIT |  |  | LICENSE |
| @radix-ui/react-visually-hidden@1.2.5 | MIT | 是 |  | LICENSE |
| @radix-ui/rect@1.1.2 | MIT | 是 |  | LICENSE |
| @radix-ui/rect@1.1.3 | MIT |  |  | LICENSE |
| @rolldown/pluginutils@1.0.0-beta.27 | MIT |  |  | LICENSE |
| @rollup/rollup-win32-x64-gnu@4.61.1 | MIT |  |  | （包内无许可文件） |
| @rollup/rollup-win32-x64-gnu@4.69.1 | MIT |  |  | LICENSE.md |
| @rollup/rollup-win32-x64-msvc@4.61.1 | MIT |  |  | （包内无许可文件） |
| @rollup/rollup-win32-x64-msvc@4.69.1 | MIT |  |  | LICENSE.md |
| @standard-schema/spec@1.1.0 | MIT |  |  | LICENSE |
| @testing-library/dom@10.4.1 | MIT |  |  | LICENSE |
| @testing-library/react@16.3.2 | MIT |  | 是 | LICENSE |
| @testing-library/react@16.3.3 | MIT |  | 是 | LICENSE |
| @types/aria-query@5.0.4 | MIT |  |  | LICENSE |
| @types/babel__core@7.20.5 | MIT |  |  | LICENSE |
| @types/babel__generator@7.27.0 | MIT |  |  | LICENSE |
| @types/babel__template@7.4.4 | MIT |  |  | LICENSE |
| @types/babel__traverse@7.28.0 | MIT |  |  | LICENSE |
| @types/chai@5.2.3 | MIT |  |  | LICENSE |
| @types/debug@4.1.13 | MIT | 是 |  | LICENSE |
| @types/deep-eql@4.0.2 | MIT |  |  | LICENSE |
| @types/estree@1.0.11 | MIT | 是 |  | LICENSE |
| @types/estree@1.0.9 | MIT |  |  | LICENSE |
| @types/estree-jsx@1.0.5 | MIT | 是 |  | LICENSE |
| @types/hast@3.0.5 | MIT | 是 |  | LICENSE |
| @types/json-schema@7.0.15 | MIT |  |  | LICENSE |
| @types/mdast@4.0.4 | MIT | 是 |  | LICENSE |
| @types/ms@2.1.0 | MIT | 是 |  | LICENSE |
| @types/node@22.19.20 | MIT |  | 是 | LICENSE |
| @types/node@22.20.7 | MIT |  | 是 | LICENSE |
| @types/react@19.2.17 | MIT |  | 是 | LICENSE |
| @types/react@19.3.3 | MIT |  | 是 | LICENSE |
| @types/react-dom@19.2.3 | MIT |  | 是 | LICENSE |
| @types/react-dom@19.3.0 | MIT |  | 是 | LICENSE |
| @types/unist@2.0.11 | MIT | 是 |  | LICENSE |
| @types/unist@3.0.3 | MIT | 是 |  | LICENSE |
| @typescript-eslint/eslint-plugin@8.61.0 | MIT |  |  | LICENSE |
| @typescript-eslint/eslint-plugin@8.74.0 | MIT |  |  | LICENSE |
| @typescript-eslint/parser@8.61.0 | MIT |  |  | LICENSE |
| @typescript-eslint/parser@8.74.0 | MIT |  |  | LICENSE |
| @typescript-eslint/project-service@8.61.0 | MIT |  |  | LICENSE |
| @typescript-eslint/project-service@8.74.0 | MIT |  |  | LICENSE |
| @typescript-eslint/scope-manager@8.61.0 | MIT |  |  | LICENSE |
| @typescript-eslint/scope-manager@8.74.0 | MIT |  |  | LICENSE |
| @typescript-eslint/tsconfig-utils@8.61.0 | MIT |  |  | LICENSE |
| @typescript-eslint/tsconfig-utils@8.74.0 | MIT |  |  | LICENSE |
| @typescript-eslint/type-utils@8.61.0 | MIT |  |  | LICENSE |
| @typescript-eslint/type-utils@8.74.0 | MIT |  |  | LICENSE |
| @typescript-eslint/types@8.61.0 | MIT |  |  | LICENSE |
| @typescript-eslint/types@8.74.0 | MIT |  |  | LICENSE |
| @typescript-eslint/typescript-estree@8.61.0 | MIT |  |  | LICENSE |
| @typescript-eslint/typescript-estree@8.74.0 | MIT |  |  | LICENSE |
| @typescript-eslint/utils@8.61.0 | MIT |  |  | LICENSE |
| @typescript-eslint/utils@8.74.0 | MIT |  |  | LICENSE |
| @typescript-eslint/visitor-keys@8.61.0 | MIT |  |  | LICENSE |
| @typescript-eslint/visitor-keys@8.74.0 | MIT |  |  | LICENSE |
| @ungap/structured-clone@1.4.0 | ISC | 是 |  | LICENSE |
| @vitejs/plugin-react@4.7.0 | MIT |  | 是 | LICENSE |
| @vitest/expect@3.2.6 | MIT |  |  | LICENSE |
| @vitest/expect@4.1.12 | MIT |  |  | LICENSE |
| @vitest/mocker@3.2.6 | MIT |  |  | LICENSE |
| @vitest/mocker@4.1.12 | MIT |  |  | LICENSE |
| @vitest/pretty-format@3.2.6 | MIT |  |  | LICENSE |
| @vitest/pretty-format@4.1.12 | MIT |  |  | LICENSE |
| @vitest/runner@3.2.6 | MIT |  |  | LICENSE |
| @vitest/runner@4.1.12 | MIT |  |  | LICENSE |
| @vitest/snapshot@3.2.6 | MIT |  |  | LICENSE |
| @vitest/snapshot@4.1.12 | MIT |  |  | LICENSE |
| @vitest/spy@3.2.6 | MIT |  |  | LICENSE |
| @vitest/spy@4.1.12 | MIT |  |  | LICENSE |
| @vitest/utils@3.2.6 | MIT |  |  | LICENSE |
| @vitest/utils@4.1.12 | MIT |  |  | LICENSE |
| acorn@8.16.0 | MIT |  |  | LICENSE |
| acorn@8.19.0 | MIT |  |  | LICENSE |
| acorn-jsx@5.3.2 | MIT |  |  | LICENSE |
| agent-base@7.1.4 | MIT |  |  | LICENSE |
| ajv@6.15.0 | MIT |  |  | LICENSE |
| ansi-regex@5.0.1 | MIT |  |  | license |
| ansi-styles@4.3.0 | MIT |  |  | license |
| ansi-styles@5.2.0 | MIT |  |  | license |
| any-promise@1.3.0 | MIT |  |  | LICENSE |
| anymatch@3.1.3 | ISC |  |  | LICENSE |
| arg@5.0.2 | MIT |  |  | LICENSE.md |
| argparse@2.0.1 | Python-2.0 |  |  | LICENSE |
| aria-hidden@1.2.6 | MIT | 是 |  | LICENSE |
| aria-query@5.3.0 | Apache-2.0 |  |  | LICENSE |
| aria-query@5.3.2 | Apache-2.0 |  |  | LICENSE |
| array-buffer-byte-length@1.0.2 | MIT |  |  | LICENSE |
| array-includes@3.1.9 | MIT |  |  | LICENSE |
| array-includes@3.2.0 | MIT |  |  | LICENSE |
| array.prototype.flat@1.3.3 | MIT |  |  | LICENSE |
| array.prototype.flatmap@1.3.3 | MIT |  |  | LICENSE |
| arraybuffer.prototype.slice@1.0.4 | MIT |  |  | LICENSE |
| assertion-error@2.0.1 | MIT |  |  | LICENSE |
| ast-types-flow@0.0.8 | MIT |  |  | LICENSE |
| async-function@1.0.0 | MIT |  |  | LICENSE |
| autoprefixer@10.5.0 | MIT |  | 是 | LICENSE |
| autoprefixer@10.7.1 | MIT |  | 是 | LICENSE |
| available-typed-arrays@1.0.7 | MIT |  |  | LICENSE |
| axe-core@4.12.1 | MPL-2.0 |  |  | LICENSE, LICENSE-3RD-PARTY.txt |
| axe-core@4.14.1 | MPL-2.0 |  |  | LICENSE, LICENSE-3RD-PARTY.txt |
| axobject-query@4.1.0 | Apache-2.0 |  |  | LICENSE |
| bail@2.0.2 | MIT | 是 |  | license |
| balanced-match@1.0.2 | MIT |  |  | LICENSE.md |
| balanced-match@4.0.4 | MIT |  |  | LICENSE.md |
| baseline-browser-mapping@2.10.35 | Apache-2.0 |  |  | LICENSE.txt |
| baseline-browser-mapping@2.11.41 | Apache-2.0 |  |  | LICENSE.txt |
| binary-extensions@2.3.0 | MIT |  |  | license |
| brace-expansion@1.1.15 | MIT |  |  | LICENSE |
| brace-expansion@1.1.22 | MIT |  |  | LICENSE |
| brace-expansion@5.0.6 | MIT |  |  | LICENSE |
| brace-expansion@5.1.2 | MIT |  |  | LICENSE |
| braces@3.0.3 | MIT |  |  | LICENSE |
| browserslist@4.28.2 | MIT |  |  | LICENSE |
| browserslist@4.29.6 | MIT |  |  | LICENSE |
| cac@6.7.14 | MIT |  |  | LICENSE |
| call-bind@1.0.9 | MIT |  |  | LICENSE |
| call-bind-apply-helpers@1.0.2 | MIT |  |  | LICENSE |
| call-bound@1.0.4 | MIT |  |  | LICENSE |
| callsites@3.1.0 | MIT |  |  | license |
| camelcase-css@2.0.1 | MIT |  |  | license |
| caniuse-lite@1.0.30001797 | CC-BY-4.0 |  |  | LICENSE |
| caniuse-lite@1.0.30001829 | CC-BY-4.0 |  |  | LICENSE |
| ccount@2.0.1 | MIT | 是 |  | license |
| chai@5.3.3 | MIT |  |  | LICENSE |
| chai@6.3.0 | MIT |  |  | LICENSE |
| chalk@4.1.2 | MIT |  |  | license |
| character-entities@2.0.2 | MIT | 是 |  | license |
| character-entities-html4@2.1.0 | MIT | 是 |  | license |
| character-entities-legacy@3.0.0 | MIT | 是 |  | license |
| character-reference-invalid@2.0.1 | MIT | 是 |  | license |
| check-error@2.1.3 | MIT |  |  | LICENSE |
| chokidar@3.6.0 | MIT |  |  | LICENSE |
| class-variance-authority@0.7.1 | Apache-2.0 | 是 | 是 | LICENSE |
| clsx@2.1.1 | MIT | 是 | 是 | license |
| color-convert@2.0.1 | MIT |  |  | LICENSE |
| color-name@1.1.4 | MIT |  |  | LICENSE |
| comma-separated-tokens@2.0.3 | MIT | 是 |  | license |
| commander@4.1.1 | MIT |  |  | LICENSE |
| concat-map@0.0.1 | MIT |  |  | LICENSE |
| convert-source-map@2.0.0 | MIT |  |  | LICENSE |
| cross-spawn@7.0.6 | MIT |  |  | LICENSE |
| cross-spawn@7.1.2 | MIT |  |  | LICENSE |
| cssesc@3.0.0 | MIT |  |  | LICENSE-MIT.txt |
| cssstyle@4.6.0 | MIT |  |  | LICENSE |
| csstype@3.2.3 | MIT |  |  | LICENSE |
| csstype@3.2.4 | MIT |  |  | LICENSE |
| damerau-levenshtein@1.0.8 | BSD-2-Clause |  |  | LICENSE |
| data-urls@5.0.0 | MIT |  |  | LICENSE.txt |
| data-view-buffer@1.0.2 | MIT |  |  | LICENSE |
| data-view-byte-length@1.0.2 | MIT |  |  | LICENSE |
| data-view-byte-offset@1.0.1 | MIT |  |  | LICENSE |
| debug@4.4.3 | MIT | 是 |  | LICENSE |
| decimal.js@10.6.0 | MIT |  |  | LICENCE.md |
| decode-named-character-reference@1.3.0 | MIT | 是 |  | license |
| deep-eql@5.0.2 | MIT |  |  | LICENSE |
| deep-is@0.1.4 | MIT |  |  | LICENSE |
| define-data-property@1.1.4 | MIT |  |  | LICENSE |
| define-properties@1.2.1 | MIT |  |  | LICENSE |
| dequal@2.0.3 | MIT | 是 |  | license |
| detect-node-es@1.1.0 | MIT | 是 |  | LICENSE |
| devlop@1.1.0 | MIT | 是 |  | license |
| didyoumean@1.2.2 | Apache-2.0 |  |  | LICENSE |
| dlv@1.1.3 | MIT |  |  | （包内无许可文件） |
| dom-accessibility-api@0.5.16 | MIT |  |  | LICENSE.md |
| dunder-proto@1.0.1 | MIT |  |  | LICENSE |
| electron-to-chromium@1.5.371 | ISC |  |  | LICENSE |
| electron-to-chromium@1.5.496 | ISC |  |  | LICENSE |
| emoji-regex@9.2.2 | MIT |  |  | LICENSE-MIT.txt |
| entities@6.0.1 | BSD-2-Clause |  |  | LICENSE |
| es-abstract@1.24.2 | MIT |  |  | LICENSE |
| es-abstract-get@1.0.0 | MIT |  |  | LICENSE |
| es-define-property@1.0.1 | MIT |  |  | LICENSE |
| es-errors@1.3.0 | MIT |  |  | LICENSE |
| es-module-lexer@1.7.0 | MIT |  |  | LICENSE |
| es-module-lexer@2.3.2 | MIT |  |  | LICENSE |
| es-object-atoms@1.1.2 | MIT |  |  | LICENSE |
| es-set-tostringtag@2.1.0 | MIT |  |  | LICENSE |
| es-shim-unscopables@1.1.0 | MIT |  |  | LICENSE |
| es-to-primitive@1.3.4 | MIT |  |  | LICENSE |
| esbuild@0.25.12 | MIT |  |  | LICENSE.md |
| escalade@3.2.0 | MIT |  |  | license |
| escape-string-regexp@4.0.0 | MIT |  |  | license |
| escape-string-regexp@5.0.0 | MIT | 是 |  | license |
| eslint@9.39.4 | MIT |  | 是 | LICENSE |
| eslint@9.39.5 | MIT |  | 是 | LICENSE |
| eslint-plugin-jsx-a11y@6.10.2 | MIT |  | 是 | LICENSE.md |
| eslint-plugin-react-hooks@5.2.0 | MIT |  | 是 | LICENSE |
| eslint-plugin-react-refresh@0.4.26 | MIT |  | 是 | LICENSE |
| eslint-scope@8.4.0 | BSD-2-Clause |  |  | LICENSE |
| eslint-visitor-keys@3.4.3 | Apache-2.0 |  |  | LICENSE |
| eslint-visitor-keys@4.2.1 | Apache-2.0 |  |  | LICENSE |
| eslint-visitor-keys@5.0.1 | Apache-2.0 |  |  | LICENSE |
| espree@10.4.0 | BSD-2-Clause |  |  | LICENSE |
| esquery@1.7.0 | BSD-3-Clause |  |  | license.txt |
| esrecurse@4.3.0 | BSD-2-Clause |  |  | （包内无许可文件） |
| estraverse@5.3.0 | BSD-2-Clause |  |  | LICENSE.BSD |
| estree-util-is-identifier-name@3.0.0 | MIT | 是 |  | license |
| estree-walker@3.0.3 | MIT |  |  | LICENSE |
| esutils@2.0.3 | BSD-2-Clause |  |  | LICENSE.BSD |
| expect-type@1.3.0 | Apache-2.0 |  |  | LICENSE |
| expect-type@1.4.0 | Apache-2.0 |  |  | LICENSE |
| extend@3.0.2 | MIT | 是 |  | LICENSE |
| fast-deep-equal@3.1.3 | MIT |  |  | LICENSE |
| fast-glob@3.3.3 | MIT |  |  | LICENSE |
| fast-json-stable-stringify@2.1.0 | MIT |  |  | LICENSE |
| fast-levenshtein@2.0.6 | MIT |  |  | LICENSE.md |
| fastq@1.20.1 | ISC |  |  | LICENSE |
| fastq@1.20.3 | ISC |  |  | LICENSE |
| fdir@6.5.0 | MIT |  |  | LICENSE |
| file-entry-cache@8.0.0 | MIT |  |  | LICENSE |
| fill-range@7.1.1 | MIT |  |  | LICENSE |
| find-up@5.0.0 | MIT |  |  | license |
| flat-cache@4.0.1 | MIT |  |  | LICENSE |
| flatted@3.4.2 | ISC |  |  | LICENSE |
| flatted@3.5.0 | ISC |  |  | LICENSE |
| for-each@0.3.5 | MIT |  |  | LICENSE |
| fraction.js@5.3.4 | MIT |  |  | LICENSE |
| function-bind@1.1.2 | MIT |  |  | LICENSE |
| function.prototype.name@1.2.0 | MIT |  |  | LICENSE |
| functions-have-names@1.2.3 | MIT |  |  | LICENSE |
| generator-function@2.0.1 | MIT |  |  | LICENSE.md |
| gensync@1.0.0-beta.2 | MIT |  |  | LICENSE |
| get-intrinsic@1.3.0 | MIT |  |  | LICENSE |
| get-nonce@1.0.1 | MIT | 是 |  | LICENSE |
| get-proto@1.0.1 | MIT |  |  | LICENSE |
| get-symbol-description@1.1.0 | MIT |  |  | LICENSE |
| glob-parent@5.1.2 | ISC |  |  | LICENSE |
| glob-parent@6.0.2 | ISC |  |  | LICENSE |
| globals@14.0.0 | MIT |  | 是 | license |
| globals@16.5.0 | MIT |  | 是 | license |
| globalthis@1.0.4 | MIT |  |  | LICENSE |
| gopd@1.2.0 | MIT |  |  | LICENSE |
| has-bigints@1.1.0 | MIT |  |  | LICENSE |
| has-flag@4.0.0 | MIT |  |  | license |
| has-property-descriptors@1.0.2 | MIT |  |  | LICENSE |
| has-proto@1.2.0 | MIT |  |  | LICENSE |
| has-symbols@1.1.0 | MIT |  |  | LICENSE |
| has-tostringtag@1.0.2 | MIT |  |  | LICENSE |
| hasown@2.0.4 | MIT |  |  | LICENSE |
| hast-util-to-jsx-runtime@2.3.7 | MIT | 是 |  | license |
| hast-util-whitespace@3.0.0 | MIT | 是 |  | license |
| html-encoding-sniffer@4.0.0 | MIT |  |  | LICENSE.txt |
| html-url-attributes@3.0.1 | MIT | 是 |  | license |
| http-proxy-agent@7.0.2 | MIT |  |  | LICENSE |
| https-proxy-agent@7.0.6 | MIT |  |  | LICENSE |
| iconv-lite@0.6.3 | MIT |  |  | LICENSE |
| ignore@5.3.2 | MIT |  |  | LICENSE-MIT |
| ignore@7.0.17 | MIT |  |  | LICENSE-MIT |
| ignore@7.0.5 | MIT |  |  | LICENSE-MIT |
| import-fresh@3.3.1 | MIT |  |  | license |
| imurmurhash@0.1.4 | MIT |  |  | （包内无许可文件） |
| inline-style-parser@0.2.9 | MIT | 是 |  | LICENSE |
| internal-slot@1.1.0 | MIT |  |  | LICENSE |
| is-alphabetical@2.0.1 | MIT | 是 |  | license |
| is-alphanumerical@2.0.1 | MIT | 是 |  | license |
| is-array-buffer@3.0.5 | MIT |  |  | LICENSE |
| is-async-function@2.1.1 | MIT |  |  | LICENSE |
| is-bigint@1.1.0 | MIT |  |  | LICENSE |
| is-binary-path@2.1.0 | MIT |  |  | license |
| is-boolean-object@1.2.2 | MIT |  |  | LICENSE |
| is-callable@1.2.7 | MIT |  |  | LICENSE |
| is-core-module@2.16.2 | MIT |  |  | LICENSE |
| is-core-module@2.18.0 | MIT |  |  | LICENSE |
| is-data-view@1.0.2 | MIT |  |  | LICENSE |
| is-date-object@1.1.0 | MIT |  |  | LICENSE |
| is-decimal@2.0.1 | MIT | 是 |  | license |
| is-document.all@1.0.0 | MIT |  |  | LICENSE |
| is-extglob@2.1.1 | MIT |  |  | LICENSE |
| is-finalizationregistry@1.1.1 | MIT |  |  | LICENSE |
| is-generator-function@1.1.2 | MIT |  |  | LICENSE |
| is-glob@4.0.3 | MIT |  |  | LICENSE |
| is-hexadecimal@2.0.1 | MIT | 是 |  | license |
| is-map@2.0.3 | MIT |  |  | LICENSE |
| is-negative-zero@2.0.3 | MIT |  |  | LICENSE |
| is-number@7.0.0 | MIT |  |  | LICENSE |
| is-number-object@1.1.1 | MIT |  |  | LICENSE |
| is-plain-obj@4.1.0 | MIT | 是 |  | license |
| is-potential-custom-element-name@1.0.1 | MIT |  |  | LICENSE-MIT.txt |
| is-regex@1.2.1 | MIT |  |  | LICENSE |
| is-set@2.0.3 | MIT |  |  | LICENSE |
| is-shared-array-buffer@1.0.4 | MIT |  |  | LICENSE |
| is-string@1.1.1 | MIT |  |  | LICENSE |
| is-symbol@1.1.1 | MIT |  |  | LICENSE |
| is-typed-array@1.1.15 | MIT |  |  | LICENSE |
| is-weakmap@2.0.2 | MIT |  |  | LICENSE |
| is-weakref@1.1.1 | MIT |  |  | LICENSE |
| is-weakset@2.0.4 | MIT |  |  | LICENSE |
| isarray@2.0.5 | MIT |  |  | LICENSE |
| isexe@2.0.0 | ISC |  |  | LICENSE |
| jiti@1.21.7 | MIT |  |  | LICENSE |
| js-tokens@4.0.0 | MIT |  |  | LICENSE |
| js-tokens@9.0.1 | MIT |  |  | LICENSE |
| js-yaml@4.2.0 | MIT |  |  | LICENSE |
| js-yaml@4.3.2 | MIT |  |  | LICENSE |
| jsdom@26.1.0 | MIT |  | 是 | LICENSE.txt |
| jsesc@3.1.0 | MIT |  |  | LICENSE-MIT.txt |
| json-buffer@3.0.1 | MIT |  |  | LICENSE |
| json-schema-traverse@0.4.1 | MIT |  |  | LICENSE |
| json-stable-stringify-without-jsonify@1.0.1 | MIT |  |  | LICENSE |
| json5@2.2.3 | MIT |  |  | LICENSE.md |
| jsx-ast-utils@3.3.5 | MIT |  |  | LICENSE.md |
| keyv@4.5.4 | MIT |  |  | （包内无许可文件） |
| klinecharts@10.0.0 | Apache-2.0 | 是 | 是 | LICENSE, NOTICE |
| klinecharts@10.1.1 | Apache-2.0 |  | 是 | LICENSE, NOTICE |
| language-subtag-registry@0.3.23 | CC0-1.0 |  |  | （包内无许可文件） |
| language-tags@1.0.9 | MIT |  |  | （包内无许可文件） |
| levn@0.4.1 | MIT |  |  | LICENSE |
| lilconfig@3.1.3 | MIT |  |  | LICENSE |
| lilconfig@3.1.5 | MIT |  |  | LICENSE |
| lines-and-columns@1.2.4 | MIT |  |  | LICENSE |
| locate-path@6.0.0 | MIT |  |  | license |
| lodash.merge@4.6.2 | MIT |  |  | LICENSE |
| longest-streak@3.1.0 | MIT | 是 |  | license |
| loupe@3.2.1 | MIT |  |  | LICENSE |
| lru-cache@10.4.3 | ISC |  |  | LICENSE |
| lru-cache@5.1.1 | ISC |  |  | LICENSE |
| lucide-react@0.511.0 | ISC | 是 | 是 | LICENSE |
| lz-string@1.5.0 | MIT |  |  | LICENSE |
| magic-string@0.30.21 | MIT |  |  | LICENSE |
| markdown-table@3.1.0 | MIT | 是 |  | license |
| math-intrinsics@1.1.0 | MIT |  |  | LICENSE |
| mdast-util-find-and-replace@3.0.4 | MIT |  |  | license |
| mdast-util-find-and-replace@3.0.5 | MIT | 是 |  | license |
| mdast-util-from-markdown@2.1.0 | MIT | 是 |  | license |
| mdast-util-gfm@3.1.0 | MIT | 是 |  | license |
| mdast-util-gfm-autolink-literal@2.1.0 | MIT |  |  | license |
| mdast-util-gfm-autolink-literal@2.1.2 | MIT | 是 |  | license |
| mdast-util-gfm-footnote@2.1.0 | MIT | 是 |  | license |
| mdast-util-gfm-strikethrough@2.0.1 | MIT | 是 |  | license |
| mdast-util-gfm-table@2.0.1 | MIT | 是 |  | license |
| mdast-util-gfm-task-list-item@2.0.1 | MIT | 是 |  | license |
| mdast-util-mdx-expression@2.0.1 | MIT | 是 |  | license |
| mdast-util-mdx-jsx@3.2.1 | MIT |  |  | license |
| mdast-util-mdx-jsx@3.2.2 | MIT | 是 |  | license |
| mdast-util-mdxjs-esm@2.0.1 | MIT | 是 |  | license |
| mdast-util-phrasing@4.1.0 | MIT | 是 |  | license |
| mdast-util-to-hast@13.2.1 | MIT | 是 |  | license |
| mdast-util-to-hast@13.2.2 | MIT | 是 |  | license |
| mdast-util-to-markdown@2.2.3 | MIT |  |  | license |
| mdast-util-to-markdown@2.2.5 | MIT | 是 |  | license |
| mdast-util-to-string@4.0.0 | MIT | 是 |  | license |
| merge2@1.4.1 | MIT |  |  | LICENSE |
| micromark@4.0.3 | MIT | 是 |  | license |
| micromark-core-commonmark@2.0.4 | MIT | 是 |  | license |
| micromark-extension-gfm@3.0.0 | MIT | 是 |  | license |
| micromark-extension-gfm-autolink-literal@2.1.0 | MIT | 是 |  | license |
| micromark-extension-gfm-footnote@2.1.0 | MIT | 是 |  | license |
| micromark-extension-gfm-strikethrough@2.1.0 | MIT | 是 |  | license |
| micromark-extension-gfm-table@2.1.2 | MIT | 是 |  | license |
| micromark-extension-gfm-tagfilter@2.0.0 | MIT | 是 |  | license |
| micromark-extension-gfm-task-list-item@2.1.0 | MIT | 是 |  | license |
| micromark-factory-destination@2.0.1 | MIT | 是 |  | license |
| micromark-factory-label@2.0.1 | MIT | 是 |  | license |
| micromark-factory-space@2.1.0 | MIT | 是 |  | license |
| micromark-factory-title@2.0.1 | MIT | 是 |  | license |
| micromark-factory-whitespace@2.0.1 | MIT | 是 |  | license |
| micromark-util-character@2.1.1 | MIT | 是 |  | license |
| micromark-util-chunked@2.0.1 | MIT | 是 |  | license |
| micromark-util-classify-character@2.0.1 | MIT | 是 |  | license |
| micromark-util-combine-extensions@2.0.1 | MIT | 是 |  | license |
| micromark-util-decode-numeric-character-reference@2.0.2 | MIT | 是 |  | license |
| micromark-util-decode-string@2.0.1 | MIT | 是 |  | license |
| micromark-util-edit-map@1.0.0 | MIT | 是 |  | license |
| micromark-util-encode@2.0.1 | MIT | 是 |  | license |
| micromark-util-html-tag-name@2.0.1 | MIT | 是 |  | license |
| micromark-util-normalize-identifier@2.0.1 | MIT | 是 |  | license |
| micromark-util-resolve-all@2.0.1 | MIT | 是 |  | license |
| micromark-util-sanitize-uri@2.0.1 | MIT | 是 |  | license |
| micromark-util-subtokenize@2.1.0 | MIT | 是 |  | license |
| micromark-util-symbol@2.0.1 | MIT | 是 |  | license |
| micromark-util-types@2.0.3 | MIT | 是 |  | license |
| micromatch@4.0.8 | MIT |  |  | LICENSE |
| minimatch@10.2.5 | BlueOak-1.0.0 |  |  | LICENSE.md |
| minimatch@11.0.10 | BlueOak-1.0.0 |  |  | LICENSE.md |
| minimatch@3.1.5 | ISC |  |  | LICENSE |
| ms@2.1.3 | MIT | 是 |  | license.md |
| mz@2.7.0 | MIT |  |  | LICENSE |
| nanoid@3.3.12 | MIT |  |  | LICENSE |
| nanoid@3.3.20 | MIT |  |  | LICENSE |
| natural-compare@1.4.0 | MIT |  |  | （包内无许可文件） |
| node-releases@2.0.47 | MIT |  |  | LICENSE |
| node-releases@2.0.66 | MIT |  |  | LICENSE |
| normalize-path@3.0.0 | MIT |  |  | LICENSE |
| nwsapi@2.2.24 | MIT |  |  | LICENSE |
| nwsapi@2.2.28 | MIT |  |  | LICENSE |
| object-assign@4.1.1 | MIT |  |  | license |
| object-hash@3.0.0 | MIT |  |  | LICENSE |
| object-inspect@1.13.4 | MIT |  |  | LICENSE |
| object-inspect@1.14.0 | MIT |  |  | LICENSE |
| object-keys@1.1.1 | MIT |  |  | LICENSE |
| object.assign@4.1.7 | MIT |  |  | LICENSE |
| object.fromentries@2.0.8 | MIT |  |  | LICENSE |
| object.values@1.2.1 | MIT |  |  | LICENSE |
| obug@2.2.1 | MIT |  |  | LICENSE |
| optionator@0.9.4 | MIT |  |  | LICENSE |
| own-keys@1.0.1 | MIT |  |  | LICENSE |
| own-keys@1.0.2 | MIT |  |  | LICENSE |
| p-limit@3.1.0 | MIT |  |  | license |
| p-locate@5.0.0 | MIT |  |  | license |
| parent-module@1.0.1 | MIT |  |  | license |
| parse-entities@4.0.2 | MIT | 是 |  | license |
| parse5@7.3.0 | MIT |  |  | LICENSE |
| path-exists@4.0.0 | MIT |  |  | license |
| path-key@3.1.1 | MIT |  |  | license |
| path-parse@1.0.7 | MIT |  |  | LICENSE |
| pathe@2.0.3 | MIT |  |  | LICENSE |
| pathval@2.0.1 | MIT |  |  | LICENSE |
| picocolors@1.1.1 | ISC |  |  | LICENSE |
| picomatch@2.3.2 | MIT |  |  | LICENSE |
| picomatch@4.0.4 | MIT |  |  | LICENSE |
| picomatch@4.0.7 | MIT |  |  | LICENSE |
| pify@2.3.0 | MIT |  |  | license |
| pirates@4.0.7 | MIT |  |  | LICENSE |
| possible-typed-array-names@1.1.0 | MIT |  |  | LICENSE |
| postcss@8.5.15 | MIT |  | 是 | LICENSE |
| postcss@8.5.34 | MIT |  | 是 | LICENSE |
| postcss-import@15.1.0 | MIT |  |  | LICENSE |
| postcss-js@4.1.0 | MIT |  |  | LICENSE |
| postcss-load-config@6.0.1 | MIT |  |  | LICENSE |
| postcss-nested@6.2.0 | MIT |  |  | LICENSE |
| postcss-selector-parser@6.1.2 | MIT |  |  | LICENSE-MIT |
| postcss-selector-parser@6.1.6 | MIT |  |  | LICENSE-MIT |
| postcss-value-parser@4.2.0 | MIT |  |  | LICENSE |
| prelude-ls@1.2.1 | MIT |  |  | LICENSE |
| prettier@3.10.1 | MIT |  | 是 | LICENSE |
| prettier@3.8.4 | MIT |  | 是 | LICENSE |
| pretty-format@27.5.1 | MIT |  |  | LICENSE |
| property-information@7.2.0 | MIT | 是 |  | license |
| punycode@2.3.1 | MIT |  |  | LICENSE-MIT.txt |
| queue-microtask@1.2.3 | MIT |  |  | LICENSE |
| react@19.2.7 | MIT | 是 | 是 | LICENSE |
| react@19.3.1 | MIT |  | 是 | LICENSE |
| react-dom@19.2.7 | MIT | 是 | 是 | LICENSE |
| react-dom@19.3.1 | MIT |  | 是 | LICENSE |
| react-is@17.0.2 | MIT |  |  | LICENSE |
| react-markdown@10.1.0 | MIT | 是 | 是 | license |
| react-refresh@0.17.0 | MIT |  |  | LICENSE |
| react-remove-scroll@2.7.2 | MIT | 是 |  | LICENSE |
| react-remove-scroll-bar@2.3.8 | MIT | 是 |  | （包内无许可文件） |
| react-style-singleton@2.2.3 | MIT | 是 |  | LICENSE |
| read-cache@1.0.0 | MIT |  |  | LICENSE |
| read-cache@1.0.2 | MIT |  |  | LICENSE |
| readdirp@3.6.0 | MIT |  |  | LICENSE |
| reflect.getprototypeof@1.0.10 | MIT |  |  | LICENSE |
| regexp.prototype.flags@1.5.4 | MIT |  |  | LICENSE |
| remark-gfm@4.0.1 | MIT | 是 | 是 | license |
| remark-parse@11.0.0 | MIT | 是 |  | license |
| remark-rehype@11.1.2 | MIT | 是 |  | license |
| remark-stringify@11.0.0 | MIT | 是 |  | license |
| resolve@1.22.12 | MIT |  |  | LICENSE |
| resolve@1.22.14 | MIT |  |  | LICENSE |
| resolve-from@4.0.0 | MIT |  |  | license |
| reusify@1.1.0 | MIT |  |  | LICENSE |
| rollup@4.61.1 | MIT |  |  | LICENSE.md |
| rollup@4.69.1 | MIT |  |  | LICENSE.md |
| rrweb-cssom@0.8.0 | MIT |  |  | LICENSE.txt |
| run-parallel@1.2.0 | MIT |  |  | LICENSE |
| safe-array-concat@1.1.4 | MIT |  |  | LICENSE |
| safe-push-apply@1.0.0 | MIT |  |  | LICENSE |
| safe-regex-test@1.1.0 | MIT |  |  | LICENSE |
| safer-buffer@2.1.2 | MIT |  |  | LICENSE |
| saxes@6.0.0 | ISC |  |  | （包内无许可文件） |
| scheduler@0.27.0 | MIT | 是 |  | LICENSE |
| scheduler@0.28.0 | MIT |  |  | LICENSE |
| semver@6.3.1 | ISC |  |  | LICENSE |
| semver@6.3.2 | ISC |  |  | LICENSE |
| semver@7.8.4 | ISC |  |  | LICENSE |
| semver@7.8.6 | ISC |  |  | LICENSE |
| set-function-length@1.2.2 | MIT |  |  | LICENSE |
| set-function-name@2.0.2 | MIT |  |  | LICENSE |
| set-proto@1.0.0 | MIT |  |  | LICENSE |
| shebang-command@2.0.0 | MIT |  |  | license |
| shebang-regex@3.0.0 | MIT |  |  | license |
| side-channel@1.1.1 | MIT |  |  | LICENSE |
| side-channel-list@1.0.1 | MIT |  |  | LICENSE |
| side-channel-map@1.0.1 | MIT |  |  | LICENSE |
| side-channel-weakmap@1.0.2 | MIT |  |  | LICENSE |
| siginfo@2.0.0 | ISC |  |  | LICENSE |
| source-map-js@1.2.1 | BSD-3-Clause |  |  | LICENSE |
| source-map-js@1.3.0 | BSD-3-Clause |  |  | LICENSE |
| space-separated-tokens@2.0.2 | MIT | 是 |  | license |
| stackback@0.0.2 | MIT |  |  | （包内无许可文件） |
| std-env@3.10.0 | MIT |  |  | LICENCE |
| std-env@4.3.0 | MIT |  |  | LICENCE |
| stop-iteration-iterator@1.1.0 | MIT |  |  | LICENSE |
| string.prototype.includes@2.0.1 | MIT |  |  | LICENSE |
| string.prototype.trim@1.2.11 | MIT |  |  | LICENSE |
| string.prototype.trimend@1.0.10 | MIT |  |  | LICENSE |
| string.prototype.trimstart@1.0.8 | MIT |  |  | LICENSE |
| stringify-entities@4.0.4 | MIT |  |  | license |
| stringify-entities@4.0.5 | MIT | 是 |  | license |
| strip-json-comments@3.1.1 | MIT |  |  | license |
| strip-literal@3.1.0 | MIT |  |  | LICENSE |
| style-to-object@2.0.2 | MIT | 是 |  | LICENSE |
| sucrase@3.35.1 | MIT |  |  | LICENSE |
| supports-color@7.2.0 | MIT |  |  | license |
| supports-preserve-symlinks-flag@1.0.0 | MIT |  |  | LICENSE |
| symbol-tree@3.2.4 | MIT |  |  | LICENSE |
| tailwind-merge@3.6.0 | MIT | 是 | 是 | LICENSE.md |
| tailwind-merge@3.7.2 | MIT |  | 是 | LICENSE.md |
| tailwindcss@3.4.19 | MIT |  | 是 | LICENSE |
| thenify@3.3.1 | MIT |  |  | LICENSE |
| thenify-all@1.6.0 | MIT |  |  | LICENSE |
| tinybench@2.9.0 | MIT |  |  | LICENSE |
| tinyexec@0.3.2 | MIT |  |  | LICENSE |
| tinyexec@1.4.0 | MIT |  |  | LICENSE |
| tinyglobby@0.2.17 | MIT |  |  | LICENSE |
| tinypool@1.1.1 | MIT |  |  | LICENSE |
| tinyrainbow@2.0.0 | MIT |  |  | LICENCE |
| tinyrainbow@3.2.0 | MIT |  |  | LICENCE |
| tinyspy@4.0.4 | MIT |  |  | LICENCE |
| tldts@6.1.86 | MIT |  |  | LICENSE |
| tldts-core@6.1.86 | MIT |  |  | LICENSE |
| to-regex-range@5.0.1 | MIT |  |  | LICENSE |
| tough-cookie@5.1.2 | BSD-3-Clause |  |  | LICENSE |
| tr46@5.1.1 | MIT |  |  | LICENSE.md |
| trim-lines@3.0.1 | MIT | 是 |  | license |
| trough@2.2.0 | MIT | 是 |  | license |
| ts-api-utils@2.5.0 | MIT |  |  | LICENSE.md |
| ts-interface-checker@0.1.13 | Apache-2.0 |  |  | LICENSE |
| tslib@2.8.1 | 0BSD | 是 |  | CopyrightNotice.txt, LICENSE.txt |
| tslib@2.9.1 | 0BSD | 是 |  | CopyrightNotice.txt, LICENSE.txt |
| type-check@0.4.0 | MIT |  |  | LICENSE |
| typed-array-buffer@1.0.3 | MIT |  |  | LICENSE |
| typed-array-byte-length@1.0.3 | MIT |  |  | LICENSE |
| typed-array-byte-offset@1.0.4 | MIT |  |  | LICENSE |
| typed-array-byte-offset@1.0.5 | MIT |  |  | LICENSE |
| typed-array-length@1.0.8 | MIT |  |  | LICENSE |
| typescript@5.8.3 | Apache-2.0 |  | 是 | LICENSE.txt |
| typescript-eslint@8.61.0 | MIT |  | 是 | LICENSE |
| typescript-eslint@8.74.0 | MIT |  | 是 | LICENSE |
| unbox-primitive@1.1.0 | MIT |  |  | LICENSE |
| undici-types@6.21.0 | MIT |  |  | LICENSE |
| unified@11.0.5 | MIT | 是 |  | license |
| unist-util-is@6.0.1 | MIT | 是 |  | license |
| unist-util-position@5.0.0 | MIT | 是 |  | license |
| unist-util-stringify-position@4.0.0 | MIT | 是 |  | license |
| unist-util-visit@5.2.0 | MIT | 是 |  | license |
| unist-util-visit-parents@6.1.0 | MIT | 是 |  | license |
| update-browserslist-db@1.2.3 | MIT |  |  | LICENSE |
| update-browserslist-db@1.4.0 | MIT |  |  | LICENSE |
| uri-js@4.4.1 | BSD-2-Clause |  |  | LICENSE |
| use-callback-ref@1.3.3 | MIT | 是 |  | LICENSE |
| use-sidecar@1.1.3 | MIT | 是 |  | LICENSE |
| util-deprecate@1.0.2 | MIT |  |  | LICENSE |
| vfile@6.0.3 | MIT | 是 |  | license |
| vfile-message@4.0.4 | MIT | 是 |  | license |
| vite@6.4.3 | MIT |  | 是 | LICENSE.md |
| vite@6.4.6 | MIT |  | 是 | LICENSE.md |
| vite-node@3.2.4 | MIT |  |  | LICENSE |
| vitest@3.2.6 | MIT |  | 是 | LICENSE.md |
| vitest@4.1.12 | MIT |  | 是 | LICENSE.md |
| w3c-xmlserializer@5.0.0 | MIT |  |  | LICENSE.md |
| webidl-conversions@7.0.0 | BSD-2-Clause |  |  | LICENSE.md |
| whatwg-encoding@3.1.1 | MIT |  |  | LICENSE.txt |
| whatwg-mimetype@4.0.0 | MIT |  |  | LICENSE.txt |
| whatwg-url@14.2.0 | MIT |  |  | LICENSE.txt |
| which@2.0.2 | ISC |  |  | LICENSE |
| which-boxed-primitive@1.1.1 | MIT |  |  | LICENSE |
| which-builtin-type@1.2.1 | MIT |  |  | LICENSE |
| which-collection@1.0.2 | MIT |  |  | LICENSE |
| which-typed-array@1.1.22 | MIT |  |  | LICENSE |
| which-typed-array@1.1.24 | MIT |  |  | LICENSE |
| why-is-node-running@2.3.0 | MIT |  |  | LICENSE |
| word-wrap@1.2.5 | MIT |  |  | LICENSE |
| ws@8.21.0 | MIT |  |  | LICENSE |
| ws@8.23.1 | MIT |  |  | LICENSE |
| xml-name-validator@5.0.0 | Apache-2.0 |  |  | LICENSE.txt |
| xmlchars@2.2.0 | MIT |  |  | LICENSE |
| yallist@3.1.1 | ISC |  |  | LICENSE |
| yocto-queue@0.1.0 | MIT |  |  | license |
| zwitch@2.0.4 | MIT | 是 |  | license |
