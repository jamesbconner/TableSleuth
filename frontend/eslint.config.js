import js from '@eslint/js'
import tseslint from '@typescript-eslint/eslint-plugin'
import tsParser from '@typescript-eslint/parser'
import reactHooks from 'eslint-plugin-react-hooks'
import eslintReact from '@eslint-react/eslint-plugin'
import globals from 'globals'

export default [
  js.configs.recommended,
  {
    files: ['**/*.{ts,tsx}'],
    languageOptions: {
      parser: tsParser,
      parserOptions: {
        ecmaFeatures: { jsx: true },
        sourceType: 'module',
      },
      globals: {
        ...globals.browser,
        ...globals.es2021,
      },
    },
    plugins: {
      '@typescript-eslint': tseslint,
      '@eslint-react': eslintReact,
      'react-hooks': reactHooks,
    },
    rules: {
      ...tseslint.configs.recommended.rules,
      ...reactHooks.configs.recommended.rules,
      // React correctness rules, listed one by one rather than taken from a
      // preset. TypeScript covers duplicate JSX props and undefined components.
      '@eslint-react/dom-no-dangerously-set-innerhtml-with-children': 'error',
      '@eslint-react/dom-no-find-dom-node': 'error',
      '@eslint-react/dom-no-hydrate': 'error',
      '@eslint-react/dom-no-render': 'error',
      '@eslint-react/dom-no-render-return-value': 'error',
      '@eslint-react/dom-no-unknown-property': 'error',
      '@eslint-react/dom-no-unsafe-target-blank': 'error',
      '@eslint-react/jsx-no-children-prop': 'error',
      '@eslint-react/jsx-no-comment-textnodes': 'error',
      '@eslint-react/no-component-will-mount': 'error',
      '@eslint-react/no-component-will-receive-props': 'error',
      '@eslint-react/no-component-will-update': 'error',
      '@eslint-react/no-direct-mutation-state': 'error',
      '@eslint-react/no-missing-component-display-name': 'error',
      '@eslint-react/no-missing-key': 'error',
      '@eslint-react/no-unsafe-component-will-mount': 'error',
      '@eslint-react/no-unsafe-component-will-receive-props': 'error',
      '@eslint-react/no-unsafe-component-will-update': 'error',
      'no-unused-vars': 'off',
      '@typescript-eslint/no-unused-vars': ['warn', { argsIgnorePattern: '^_' }],
      '@typescript-eslint/no-explicit-any': 'warn',
      // TypeScript's own compiler is authoritative for undefined-symbol
      // detection (ambient types, JSX namespace, etc.) — no-undef produces
      // false positives on TS-only constructs that tsc already catches.
      'no-undef': 'off',
      // Complexity limit. It may only ever be lowered.
      complexity: ['error', 15],
    },
  },
  {
    files: ['**/tests/**/*.{ts,tsx}'],
    rules: {
      // Test-only wrapper components (renderHook's `wrapper` option, etc.)
      // are never rendered outside the test itself — no debugging value
      // from a displayName.
      '@eslint-react/no-missing-component-display-name': 'off',
    },
  },
  {
    // Hooks boundary: pages and
    // components consume data through `@/hooks/*`; they never call the API
    // client or the query client themselves, so cache keys and invalidation
    // stay in one layer.
    files: ['src/pages/**/*.{ts,tsx}', 'src/components/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          paths: [
            {
              name: '@/api/client',
              message: 'Pages and components must go through a hook in src/hooks/ instead of calling the API client.',
            },
          ],
          // Also catch relative spellings such as '../api/client'.
          patterns: [
            {
              group: ['**/api/client'],
              message: 'Pages and components must go through a hook in src/hooks/ instead of calling the API client.',
            },
          ],
        },
      ],
      'no-restricted-syntax': [
        'error',
        {
          selector: "CallExpression[callee.name='useQueryClient']",
          message: 'Pages and components must not use the query client; put the cache logic in a hook in src/hooks/.',
        },
      ],
    },
  },
  {
    // Test bodies are long linear scripts; the limit targets production code.
    files: ['src/tests/**'],
    rules: { complexity: 'off' },
  },
  {
    ignores: ['dist/**', 'node_modules/**', 'src/api/generated.ts'],
  },
]
