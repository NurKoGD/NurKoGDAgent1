import {
  Check,
  KeyRound,
  LoaderCircle,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Trash2,
  X,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'

import {
  activateLLMProfile,
  createLLMProfile,
  deleteLLMProfile,
  listLLMProfiles,
  testLLMProfile,
  updateLLMProfile,
  type LLMProfile,
  type LLMProfileInput,
} from '../lib/api'
import {
  canActivateProfile,
  hasConfiguredSecret,
  isEditableProfile,
  providerPreset,
  statusLabel,
  validateProfileForm,
} from '../lib/llmProfiles'

const PROVIDERS = [
  { value: 'deepseek', label: 'DeepSeek' },
  { value: 'openai', label: 'OpenAI' },
  { value: 'openrouter', label: 'OpenRouter' },
  { value: 'qwen', label: '通义千问兼容接口' },
  { value: 'custom', label: '自定义' },
] as const

type FormState = LLMProfileInput & { clear_api_key: boolean }

const EMPTY_FORM: FormState = {
  name: '',
  provider: 'deepseek',
  base_url: providerPreset('deepseek').base_url,
  model: providerPreset('deepseek').model,
  api_key: '',
  clear_api_key: false,
}

function statusClass(status: LLMProfile['last_test_status']): string {
  if (status === 'tools_ok') return 'text-ok'
  if (status === 'text_ok') return 'text-info'
  if (status === 'failed') return 'text-danger'
  return 'text-fg-subtle'
}

function ProfileStatus({ profile }: { profile: LLMProfile }) {
  return (
    <span className={`inline-flex items-center gap-1 text-[0.6875rem] ${statusClass(profile.last_test_status)}`}>
      {profile.last_test_status === 'tools_ok' ? <Check size={12} aria-hidden /> : null}
      {statusLabel(profile.last_test_status)}
    </span>
  )
}

function toForm(profile: LLMProfile): FormState {
  return {
    name: profile.name,
    provider: profile.provider,
    base_url: profile.base_url,
    model: profile.model,
    api_key: '',
    clear_api_key: false,
  }
}

export default function ModelProfilesPanel() {
  const [profiles, setProfiles] = useState<LLMProfile[]>([])
  const [activeId, setActiveId] = useState('env-default')
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [workingId, setWorkingId] = useState<string | null>(null)
  const [editing, setEditing] = useState<LLMProfile | null>(null)
  const [formOpen, setFormOpen] = useState(false)
  const [form, setForm] = useState<FormState>(EMPTY_FORM)
  const [formError, setFormError] = useState('')
  const [listError, setListError] = useState('')

  const editable = editing ? isEditableProfile(editing) : true
  const requiresKey = !editing || !hasConfiguredSecret(editing)
  const formTitle = editing ? '编辑模型配置' : '新增模型配置'

  const load = async () => {
    setLoading(true)
    setListError('')
    try {
      const result = await listLLMProfiles()
      setProfiles(result.profiles)
      setActiveId(result.active_profile_id)
    } catch {
      setListError('模型配置加载失败，请稍后重试')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const activeProfile = useMemo(
    () => profiles.find((profile) => profile.id === activeId),
    [profiles, activeId],
  )

  function beginCreate() {
    setFormOpen(true)
    setEditing(null)
    setForm({ ...EMPTY_FORM })
    setFormError('')
  }

  function beginEdit(profile: LLMProfile) {
    if (!isEditableProfile(profile)) return
    setFormOpen(true)
    setEditing(profile)
    setForm(toForm(profile))
    setFormError('')
  }

  function closeForm() {
    setFormOpen(false)
    setEditing(null)
    setForm({ ...EMPTY_FORM, api_key: '' })
    setFormError('')
  }

  function changeProvider(provider: string) {
    const preset = providerPreset(provider)
    setForm((current) => ({
      ...current,
      provider,
      base_url: preset.base_url,
      model: preset.model,
    }))
  }

  async function save() {
    const errors = validateProfileForm(form, requiresKey && !form.clear_api_key)
    if (errors.length > 0) {
      setFormError(errors.join('；'))
      return
    }
    setSaving(true)
    setFormError('')
    try {
      if (editing) {
        const patch = {
          name: form.name,
          provider: form.provider,
          base_url: form.base_url,
          model: form.model,
          ...(form.api_key.trim() ? { api_key: form.api_key } : {}),
          ...(form.clear_api_key ? { clear_api_key: true } : {}),
        }
        await updateLLMProfile(editing.id, patch)
      } else {
        await createLLMProfile({
          name: form.name,
          provider: form.provider,
          base_url: form.base_url,
          model: form.model,
          api_key: form.api_key,
        })
      }
      closeForm()
      await load()
    } catch {
      setFormError('保存失败，请检查地址、模型名称和 API Key')
    } finally {
      setSaving(false)
    }
  }

  async function test(profile: LLMProfile) {
    setWorkingId(profile.id)
    try {
      const result = await testLLMProfile(profile.id)
      setProfiles((current) =>
        current.map((item) =>
          item.id === profile.id
            ? { ...item, last_test_status: result.status, last_test_message: result.message }
            : item,
        ),
      )
    } catch {
      setListError('连接测试失败，请检查配置后重试')
    } finally {
      setWorkingId(null)
    }
  }

  async function activate(profile: LLMProfile) {
    if (!canActivateProfile(profile, activeId)) return
    setWorkingId(profile.id)
    try {
      await activateLLMProfile(profile.id)
      await load()
    } catch {
      setListError('启用模型失败，请稍后重试')
    } finally {
      setWorkingId(null)
    }
  }

  async function remove(profile: LLMProfile) {
    if (!isEditableProfile(profile)) return
    if (!window.confirm(`确定删除“${profile.name}”吗？`)) return
    setWorkingId(profile.id)
    try {
      const result = await deleteLLMProfile(profile.id)
      setActiveId(result.active_profile_id)
      await load()
    } catch {
      setListError('删除模型失败，请稍后重试')
    } finally {
      setWorkingId(null)
    }
  }

  return (
    <section className="border-t border-line pt-4" aria-labelledby="model-profiles-heading">
      <div className="mb-2 flex items-center justify-between">
        <div>
          <h3 id="model-profiles-heading" className="text-xs font-medium text-fg-strong">模型连接</h3>
          <p className="mt-0.5 text-[0.6875rem] text-fg-subtle">个人配置 · 当前：{activeProfile?.name ?? '环境变量默认模型'}</p>
        </div>
        <button
          type="button"
          onClick={beginCreate}
          aria-label="新增模型配置"
          className="grid size-7 place-items-center rounded-md text-fg-muted transition hover:bg-surface-raised hover:text-fg"
        >
          <Plus size={14} aria-hidden />
        </button>
      </div>

      {listError && <p className="mb-2 text-xs text-danger">{listError}</p>}
      {loading ? (
        <div className="flex items-center gap-2 text-xs text-fg-subtle"><LoaderCircle size={13} className="animate-spin" aria-hidden />正在加载模型配置…</div>
      ) : (
        <div className="space-y-1.5">
          {profiles.map((profile) => {
            const isActive = profile.id === activeId
            const busy = workingId === profile.id
            return (
              <div key={profile.id} className={`rounded-lg border px-2.5 py-2 ${isActive ? 'border-info bg-info-soft' : 'border-line bg-surface'}`}>
                <div className="flex items-start gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <p className="truncate text-xs font-medium text-fg-strong">{profile.name}</p>
                      {isActive && <span className="shrink-0 text-[0.625rem] text-info">当前</span>}
                    </div>
                    <p className="mt-0.5 truncate text-[0.6875rem] text-fg-muted">{profile.provider} · {profile.model}</p>
                    <div className="mt-1 flex items-center gap-2">
                      <ProfileStatus profile={profile} />
                      <span className="inline-flex items-center gap-1 text-[0.6875rem] text-fg-subtle">
                        <KeyRound size={11} aria-hidden />{profile.has_api_key ? '已配置' : '未配置'}
                      </span>
                    </div>
                  </div>
                  {busy && <LoaderCircle size={14} className="mt-1 shrink-0 animate-spin text-fg-subtle" aria-label="处理中" />}
                </div>
                <div className="mt-2 flex items-center gap-1 border-t border-line pt-1.5">
                  <button type="button" onClick={() => void test(profile)} disabled={busy || profile.id === 'env-default'} className="inline-flex min-h-7 items-center gap-1 rounded-md px-1.5 text-[0.6875rem] text-info transition hover:bg-info-soft disabled:cursor-not-allowed disabled:opacity-50">
                    <RefreshCw size={12} aria-hidden />测试
                  </button>
                  {isEditableProfile(profile) ? (
                    <>
                      <button type="button" onClick={() => beginEdit(profile)} disabled={busy} aria-label={`编辑${profile.name}`} className="grid size-7 place-items-center rounded-md text-fg-subtle transition hover:bg-surface-raised hover:text-fg disabled:opacity-50"><Pencil size={12} aria-hidden /></button>
                      {!isActive && <button type="button" onClick={() => void activate(profile)} disabled={busy} className="inline-flex min-h-7 items-center gap-1 rounded-md px-1.5 text-[0.6875rem] text-info transition hover:bg-info-soft disabled:opacity-50"><Play size={12} aria-hidden />启用</button>}
                      <button type="button" onClick={() => void remove(profile)} disabled={busy} aria-label={`删除${profile.name}`} className="ml-auto grid size-7 place-items-center rounded-md text-danger transition hover:bg-danger-soft disabled:opacity-50"><Trash2 size={12} aria-hidden /></button>
                    </>
                  ) : canActivateProfile(profile, activeId) ? (
                    <button type="button" onClick={() => void activate(profile)} disabled={busy} className="inline-flex min-h-7 items-center gap-1 rounded-md px-1.5 text-[0.6875rem] text-info transition hover:bg-info-soft disabled:opacity-50"><Play size={12} aria-hidden />启用</button>
                  ) : null}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {formOpen && editable && (
        <div className="mt-3 rounded-lg border border-line bg-surface-sunken p-3">
          <div className="mb-2 flex items-center justify-between">
            <h4 className="text-xs font-medium text-fg-strong">{formTitle}</h4>
            <button type="button" onClick={closeForm} aria-label="关闭模型配置表单" className="grid size-6 place-items-center rounded-md text-fg-subtle hover:bg-surface-raised hover:text-fg"><X size={13} aria-hidden /></button>
          </div>
          <div className="space-y-2">
            <label className="block text-[0.6875rem] text-fg-muted">配置名称<input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} className="mt-1 w-full rounded-md border border-line-strong bg-surface px-2 py-1.5 text-xs text-fg outline-none focus:border-info" /></label>
            <label className="block text-[0.6875rem] text-fg-muted">提供商<select value={form.provider} onChange={(event) => changeProvider(event.target.value)} className="mt-1 w-full rounded-md border border-line-strong bg-surface px-2 py-1.5 text-xs text-fg outline-none focus:border-info">{PROVIDERS.map((provider) => <option key={provider.value} value={provider.value}>{provider.label}</option>)}</select></label>
            <label className="block text-[0.6875rem] text-fg-muted">API Base URL<input value={form.base_url} onChange={(event) => setForm({ ...form, base_url: event.target.value })} className="mt-1 w-full rounded-md border border-line-strong bg-surface px-2 py-1.5 text-xs text-fg outline-none focus:border-info" /></label>
            <label className="block text-[0.6875rem] text-fg-muted">模型名称<input value={form.model} onChange={(event) => setForm({ ...form, model: event.target.value })} className="mt-1 w-full rounded-md border border-line-strong bg-surface px-2 py-1.5 text-xs text-fg outline-none focus:border-info" /></label>
            <label className="block text-[0.6875rem] text-fg-muted">API Key<input type="password" autoComplete="new-password" value={form.api_key} onChange={(event) => setForm({ ...form, api_key: event.target.value })} placeholder={editing && hasConfiguredSecret(editing) ? '已配置，留空表示不修改' : '粘贴 API Key'} className="mt-1 w-full rounded-md border border-line-strong bg-surface px-2 py-1.5 text-xs text-fg outline-none focus:border-info" /></label>
            {editing && hasConfiguredSecret(editing) && <label className="flex items-center gap-2 text-[0.6875rem] text-fg-muted"><input type="checkbox" checked={form.clear_api_key} onChange={(event) => setForm({ ...form, clear_api_key: event.target.checked })} />清除已保存的 API Key</label>}
          </div>
          {formError && <p className="mt-2 text-[0.6875rem] text-danger">{formError}</p>}
          <button type="button" onClick={() => void save()} disabled={saving} className="mt-3 inline-flex min-h-8 w-full items-center justify-center gap-1.5 rounded-md bg-emphasis px-2.5 text-xs text-on-emphasis transition hover:bg-emphasis-hover disabled:cursor-not-allowed disabled:opacity-50">
            {saving ? <LoaderCircle size={13} className="animate-spin" aria-hidden /> : <Check size={13} aria-hidden />}保存配置
          </button>
        </div>
      )}
    </section>
  )
}
