import vue from 'eslint-plugin-vue'
import tsParser from '@typescript-eslint/parser'

export default [
  ...vue.configs['flat/recommended'],
  { files: ['**/*.ts'], languageOptions: { parser: tsParser } },
  { files: ['**/*.vue'], languageOptions: { parserOptions: { parser: tsParser } } },
  { ignores: ['dist/**', 'node_modules/**', 'src/api/openapi.ts'] },
]
