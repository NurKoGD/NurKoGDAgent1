import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  providerPreset,
  statusLabel,
  validateProfileForm,
  isEditableProfile,
  hasConfiguredSecret,
  canActivateProfile,
} from './llmProfiles.ts'

test('预设只填充 base url 和 model', () => {
  assert.deepEqual(providerPreset('deepseek'), {
    provider: 'deepseek',
    base_url: 'https://api.deepseek.com',
    model: 'deepseek-chat',
  })
})

test('表单校验拒绝缺少名称、模型和密钥的新配置', () => {
  assert.deepEqual(
    validateProfileForm({ name: '', base_url: 'bad', model: '', api_key: '' }),
    ['请填写配置名称', '请输入完整的 API Base URL', '请填写模型名称', '请填写 API Key'],
  )
})

test('状态文案区分文本兼容和工具兼容', () => {
  assert.equal(statusLabel('text_ok'), '可对话，但不支持完整数据分析')
  assert.equal(statusLabel('tools_ok'), '支持工具调用')
})

test('环境变量默认配置不可编辑或删除，密钥状态只显示布尔值', () => {
  assert.equal(isEditableProfile({ source: 'env', is_env_default: true }), false)
  assert.equal(isEditableProfile({ source: 'user', is_env_default: false }), true)
  assert.equal(hasConfiguredSecret({ has_api_key: true }), true)
  assert.equal(hasConfiguredSecret({ has_api_key: false }), false)
})

test('环境变量默认配置在已有个人配置时仍可切换', () => {
  assert.equal(canActivateProfile({ source: 'env', is_env_default: true, id: 'env-default' }, 'custom-id'), true)
  assert.equal(canActivateProfile({ source: 'env', is_env_default: true, id: 'env-default' }, 'env-default'), false)
  assert.equal(canActivateProfile({ source: 'user', is_env_default: false, id: 'custom-id' }, 'env-default'), true)
})
