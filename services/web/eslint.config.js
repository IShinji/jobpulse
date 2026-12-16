// dev-baseline: Web / TypeScript 的 ESLint（flat config）基线。
// 依赖：eslint、@eslint/js、typescript-eslint、globals。React 项目在此基础上追加 react-hooks 等插件。
// 门禁命令：eslint . --max-warnings 0（warning 也失败）；行内压制注释与 TS 忽略指令由 guards/suppression-guard.sh 拦截。
import js from '@eslint/js'
import globals from 'globals'
import tseslint from 'typescript-eslint'
import { defineConfig, globalIgnores } from 'eslint/config'

// 敏感键名（口令 / 密钥 / 令牌 / 支付卡字段等）禁止作为 Web Storage 键写入
const SENSITIVE_KEY = '/(cvv|cvc|card[_-]?number|(^|[^a-z])pan([^a-z]|$)|secret|passw|passcode|(^|[^a-z])pin([^a-z]|$)|token|private[_-]?key|mnemonic)/i'

export default defineConfig([
  globalIgnores(['dist', 'node_modules', '**/gen/**']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [js.configs.recommended, tseslint.configs.strict],
    rules: {
      '@typescript-eslint/no-unused-vars': ['error', {
        ignoreRestSiblings: true,
        argsIgnorePattern: '^_',
        varsIgnorePattern: '^_',
      }],
      // god-object 守卫：单文件 1500 行上限（测试在下方关闭）
      'max-lines': ['error', { max: 1500, skipBlankLines: false, skipComments: false }],
      // 禁止遗留调试日志（保留 warn / error）
      'no-restricted-properties': ['error',
        { object: 'console', property: 'log', message: '禁止 console.log，请使用 console.warn/error 或项目日志封装。' },
        { object: 'console', property: 'debug', message: '禁止 console.debug。' },
        { object: 'console', property: 'info', message: '禁止 console.info。' },
      ],
      'no-eval': 'error',
      'no-implied-eval': 'error',
      'no-new-func': 'error',
      // 复杂度上限：新项目从这里起步；存量项目可从更高值逐档下调（棘轮），不得上调
      complexity: ['error', 20],
      'max-depth': ['error', 4],
      'max-params': ['error', 5],
      'no-restricted-syntax': ['error',
        {
          selector: `CallExpression[callee.property.name='setItem'][arguments.0.value=${SENSITIVE_KEY}]`,
          message: '禁止把敏感键名写入 localStorage / sessionStorage。',
        },
        {
          selector: `CallExpression[callee.property.name='setItem'][arguments.0.type='TemplateLiteral'][arguments.0.quasis.0.value.raw=${SENSITIVE_KEY}]`,
          message: '禁止把敏感键名写入 localStorage / sessionStorage。',
        },
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: '禁止 dangerouslySetInnerHTML；富文本需走带净化的统一封装。',
        },
        {
          selector: 'AssignmentExpression[left.property.name=/^(innerHTML|outerHTML)$/]',
          message: '禁止直接写 innerHTML / outerHTML，请使用 textContent 或 DOM API。',
        },
        {
          selector: "CallExpression[callee.property.name='insertAdjacentHTML']",
          message: '禁止 insertAdjacentHTML，请使用 DOM API。',
        },
        {
          // 明文 http:// 仅放行本机回环与 XML 命名空间
          selector: 'Literal[value=/^http:[/][/](?!(localhost|127[.]0[.]0[.]1)([:/]|$)|www[.]w3[.]org[/])/]',
          message: '禁止 http:// 明文 URL（localhost / 127.0.0.1 / xmlns 除外），请使用 https://。',
        },
        {
          selector: 'TemplateElement[value.raw=/^http:[/][/](?!(localhost|127[.]0[.]0[.]1)([:/]|$))/]',
          message: '禁止 http:// 明文 URL（localhost / 127.0.0.1 除外），请使用 https://。',
        },
      ],
    },
    languageOptions: {
      ecmaVersion: 2022,
      globals: globals.browser,
    },
  },
  {
    // 测试：允许非空断言与调试输出，不受行数 / 复杂度上限约束
    files: ['**/*.test.{ts,tsx}', '**/*.spec.{ts,tsx}'],
    rules: {
      '@typescript-eslint/no-non-null-assertion': 'off',
      'max-lines': 'off',
      'no-restricted-properties': 'off',
      'no-restricted-syntax': 'off',
      complexity: 'off',
      'max-depth': 'off',
      'max-params': 'off',
    },
  },
])
