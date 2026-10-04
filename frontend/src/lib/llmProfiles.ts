export type LLMProbeStatus = 'unknown' | 'text_ok' | 'tools_ok' | 'failed'

export interface LLMProviderPreset {
  provider: string
  base_url: string
  model: string
}

export interface LLMProfileLike {
  id?: string
  source?: string
  is_env_default?: boolean
  has_api_key?: boolean
}

const PRESETS: Record<string, LLMProviderPreset> = {
  deepseek: {
    provider: 'deepseek',
    base_url: 'https://api.deepseek.com',
    model: 'deepseek-chat',
  },
  openai: {
    provider: 'openai',
    base_url: 'https://api.openai.com/v1',
    model: 'gpt-4o-mini',
  },
  openrouter: {
    provider: 'openrouter',
    base_url: 'https://openrouter.ai/api/v1',
    model: 'openai/gpt-4o-mini',
  },
  qwen: {
    provider: 'qwen',
    base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    model: 'qwen-plus',
  },
  custom: { provider: 'custom', base_url: '', model: '' },
}

export function providerPreset(provider: string): LLMProviderPreset {
  return PRESETS[provider] ?? PRESETS.custom
}

export function statusLabel(status: LLMProbeStatus | string | null | undefined): string {
  if (status === 'tools_ok') return '支持工具调用'
  if (status === 'text_ok') return '可对话，但不支持完整数据分析'
  if (status === 'failed') return '连接失败'
  return '未测试'
}

export function validateProfileForm(form: {
  name?: string
  base_url?: string
  model?: string
  api_key?: string
}, requireKey = true): string[] {
  const errors: string[] = []
  if (!form.name?.trim()) errors.push('请填写配置名称')
  try {
    const url = new URL(form.base_url ?? '')
    if (!['http:', 'https:'].includes(url.protocol) || !url.hostname) {
      errors.push('请输入完整的 API Base URL')
    }
  } catch {
    errors.push('请输入完整的 API Base URL')
  }
  if (!form.model?.trim()) errors.push('请填写模型名称')
  if (requireKey && !form.api_key?.trim()) errors.push('请填写 API Key')
  return errors
}

export function isEditableProfile(profile: LLMProfileLike): boolean {
  return profile.source !== 'env' && profile.is_env_default !== true
}

export function canActivateProfile(profile: LLMProfileLike, activeId: string): boolean {
  return profile.id !== activeId
}

export function hasConfiguredSecret(profile: LLMProfileLike): boolean {
  return profile.has_api_key === true
}
