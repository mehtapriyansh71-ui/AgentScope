import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Save, Wifi } from 'lucide-react'
import { AppShell } from '../components/layout/AppShell'
import { LoadingState } from '../components/common/StateBlocks'
import { api } from '../services/api'

const CATEGORIES = [
  'General',
  'Customer Support',
  'Research',
  'Data Analysis',
  'Coding',
  'Custom',
]

export function AgentFormPage() {
  const { agentId } = useParams()
  const isEdit = Boolean(agentId)
  const navigate = useNavigate()

  const [loading, setLoading] = useState(isEdit)
  const [profiles, setProfiles] = useState([])
  const [envOptions, setEnvOptions] = useState([])
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [error, setError] = useState(null)
  const [testFeedback, setTestFeedback] = useState(null)

  const [form, setForm] = useState({
    name: '',
    description: '',
    category: 'General',
    mode: 'DEMO',
    provider: 'demo',
    model_id: '',
    base_url: '',
    credential_mode: 'env', // 'env' | 'direct'
    credential_ref: 'OPENAI_API_KEY',
    api_key: '',
    has_stored_key: false,
    clear_stored_key: false,
    system_instructions: '',
    request_timeout_sec: 30,
    evaluation_profile_id: '',
    evaluation_mode: 'Reference-based',
    is_active: true,
  })

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const [profileList, envList, existing] = await Promise.all([
          api.listEvaluationProfiles(),
          api.listEnvCredentials(),
          isEdit ? api.getAgent(agentId) : Promise.resolve(null),
        ])
        if (!active) return
        setProfiles(profileList || [])
        setEnvOptions(envList || [])

        const defaultProfile = (profileList || []).find((p) => p.is_default) || profileList?.[0]

        if (existing) {
          setForm({
            name: existing.name || '',
            description: existing.description || '',
            category: existing.category || 'General',
            mode: existing.mode || 'DEMO',
            provider: existing.provider || 'demo',
            model_id: existing.model_id || '',
            base_url: existing.base_url || '',
            credential_mode: existing.has_stored_key && !existing.credential_ref ? 'direct' : 'env',
            credential_ref: existing.credential_ref || 'OPENAI_API_KEY',
            api_key: '',
            has_stored_key: existing.has_stored_key,
            clear_stored_key: false,
            system_instructions: existing.system_instructions || '',
            request_timeout_sec: existing.request_timeout_sec || 30,
            evaluation_profile_id: existing.evaluation_profile_id || defaultProfile?.id || '',
            evaluation_mode: existing.evaluation_mode || 'Reference-based',
            is_active: Boolean(existing.is_active),
          })
        } else if (defaultProfile) {
          setForm((prev) => ({ ...prev, evaluation_profile_id: defaultProfile.id }))
        }
      } catch (err) {
        if (active) setError(err.message)
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    return () => {
      active = false
    }
  }, [agentId, isEdit])

  const updateField = (key, value) => {
    setForm((prev) => {
      const next = { ...prev, [key]: value }
      if (key === 'mode') {
        if (value === 'DEMO') {
          next.provider = 'demo'
        } else if (prev.provider === 'demo') {
          next.provider = 'openai'
          next.credential_ref = 'OPENAI_API_KEY'
        }
      }
      if (key === 'provider' && prev.mode === 'LIVE') {
        if (value === 'openai') next.credential_ref = 'OPENAI_API_KEY'
        if (value === 'anthropic') next.credential_ref = 'ANTHROPIC_API_KEY'
        if (value === 'google') next.credential_ref = 'GOOGLE_API_KEY'
        if (value === 'custom') next.credential_ref = 'CUSTOM_LLM_API_KEY'
      }
      return next
    })
  }

  const validateClient = () => {
    if (!form.name.trim()) return 'Agent display name is required.'
    if (!form.description.trim()) return 'Agent description is required.'
    const timeoutVal = Number(form.request_timeout_sec)
    if (Number.isNaN(timeoutVal) || timeoutVal < 5 || timeoutVal > 300) {
      return 'Request timeout must be between 5 and 300 seconds.'
    }
    if (form.mode === 'LIVE') {
      if (form.provider === 'demo') return 'Select a live provider (OpenAI, Anthropic, Google, or Custom).'
      if (!form.model_id.trim()) return 'Exact Model ID is required for Live mode.'
      if (form.provider === 'custom' && !form.base_url.trim()) {
        return 'Base URL is required for Custom OpenAI-compatible provider.'
      }
      if (!form.system_instructions.trim()) return 'System instructions are required for Live mode.'
      if (form.credential_mode === 'direct' && !form.api_key.trim() && !(form.has_stored_key && !form.clear_stored_key)) {
        return 'Provide an API key or switch to an environment variable credential reference.'
      }
      if (form.credential_mode === 'env' && !form.credential_ref) {
        return 'Select a credential environment variable.'
      }
    }
    return null
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    const clientErr = validateClient()
    if (clientErr) {
      setError(clientErr)
      return
    }

    setSaving(true)
    setError(null)

    const payload = {
      name: form.name.trim(),
      description: form.description.trim(),
      category: form.category,
      mode: form.mode,
      provider: form.mode === 'DEMO' ? 'demo' : form.provider,
      model_id: form.mode === 'LIVE' ? form.model_id.trim() : null,
      base_url: form.mode === 'LIVE' && form.provider === 'custom' ? form.base_url.trim() : null,
      credential_ref: form.mode === 'LIVE' && form.credential_mode === 'env' ? form.credential_ref : null,
      api_key: form.mode === 'LIVE' && form.credential_mode === 'direct' && form.api_key.trim() ? form.api_key.trim() : null,
      clear_stored_key: Boolean(form.clear_stored_key),
      system_instructions: form.system_instructions,
      request_timeout_sec: Number(form.request_timeout_sec),
      evaluation_profile_id: form.evaluation_profile_id ? Number(form.evaluation_profile_id) : null,
      evaluation_mode: form.evaluation_mode,
      applicable_suites: [],
      is_active: form.is_active,
    }

    try {
      const saved = isEdit
        ? await api.updateAgent(agentId, payload)
        : await api.createAgent(payload)
      navigate(`/agents/${saved.id}`)
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const handleTestExisting = async () => {
    if (!isEdit) return
    setTesting(true)
    setTestFeedback(null)
    try {
      const res = await api.testAgentConnection(agentId)
      setTestFeedback(res)
    } catch (err) {
      setTestFeedback({ ok: false, message: err.message })
    } finally {
      setTesting(false)
    }
  }

  return (
    <AppShell
      title={isEdit ? 'Edit Agent Configuration' : 'Add Custom Agent'}
      subtitle="Configure a Demo or Live agent on the shared monitoring and evaluation pipeline"
      actions={
        <Link to="/agents" className="btn btn-ghost">
          <ArrowLeft size={15} aria-hidden="true" />
          Back to Agents
        </Link>
      }
    >
      {loading ? (
        <LoadingState message="Loading agent configuration..." />
      ) : (
        <form onSubmit={handleSubmit} noValidate style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
          {error ? (
            <div className="alert alert-error" role="alert">
              <span>{error}</span>
            </div>
          ) : null}

          {testFeedback ? (
            <div className={`alert ${testFeedback.ok ? 'alert-success' : 'alert-error'}`} role="status">
              <span>{testFeedback.message}</span>
            </div>
          ) : null}

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">1. Basic Information</h2>
                <p className="card-desc">Identity, category, and whether the agent executes locally or via a live API.</p>
              </div>
            </div>
            <div className="grid grid-2">
              <div className="form-group">
                <label className="form-label" htmlFor="agent-name">
                  Agent Display Name <span className="required-star">*</span>
                </label>
                <input
                  id="agent-name"
                  className="form-input"
                  value={form.name}
                  onChange={(e) => updateField('name', e.target.value)}
                  placeholder="e.g. Finance Policy Agent"
                  required
                />
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="agent-category">
                  Category <span className="required-star">*</span>
                </label>
                <select
                  id="agent-category"
                  className="form-select"
                  value={form.category}
                  onChange={(e) => updateField('category', e.target.value)}
                >
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-group" style={{ gridColumn: '1 / -1' }}>
                <label className="form-label" htmlFor="agent-desc">
                  Description <span className="required-star">*</span>
                </label>
                <textarea
                  id="agent-desc"
                  className="form-textarea"
                  value={form.description}
                  onChange={(e) => updateField('description', e.target.value)}
                  placeholder="Explain what this agent handles and its expected role."
                  required
                />
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="agent-mode">
                  Execution Mode <span className="required-star">*</span>
                </label>
                <select
                  id="agent-mode"
                  className="form-select"
                  value={form.mode}
                  onChange={(e) => updateField('mode', e.target.value)}
                >
                  <option value="DEMO">DEMO — Local deterministic handler (no API key required)</option>
                  <option value="LIVE">LIVE — Real external model API call</option>
                </select>
              </div>

              <div className="form-group" style={{ justifyContent: 'center' }}>
                <label className="form-label" htmlFor="agent-active">
                  Active Status
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
                  <input
                    id="agent-active"
                    type="checkbox"
                    checked={form.is_active}
                    onChange={(e) => updateField('is_active', e.target.checked)}
                  />
                  <span>{form.is_active ? 'Enabled (accepts new runs)' : 'Disabled (historical runs preserved)'}</span>
                </label>
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">2. Provider Configuration</h2>
                <p className="card-desc">
                  {form.mode === 'DEMO'
                    ? 'Demo mode uses deterministic local tools and requires no external credentials.'
                    : 'Live mode requires an exact provider, Model ID, system instructions, and backend credential.'}
                </p>
              </div>
              {isEdit && form.mode === 'LIVE' ? (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={testing}
                  onClick={handleTestExisting}
                >
                  <Wifi size={14} aria-hidden="true" />
                  {testing ? 'Testing...' : 'Test Connection'}
                </button>
              ) : null}
            </div>

            <div className="grid grid-2">
              <div className="form-group">
                <label className="form-label" htmlFor="agent-provider">
                  Provider <span className="required-star">*</span>
                </label>
                <select
                  id="agent-provider"
                  className="form-select"
                  value={form.mode === 'DEMO' ? 'demo' : form.provider}
                  disabled={form.mode === 'DEMO'}
                  onChange={(e) => updateField('provider', e.target.value)}
                >
                  {form.mode === 'DEMO' ? (
                    <option value="demo">Demo (Local Deterministic Adapter)</option>
                  ) : (
                    <>
                      <option value="openai">OpenAI</option>
                      <option value="anthropic">Anthropic</option>
                      <option value="google">Google Gemini</option>
                      <option value="custom">Custom OpenAI-compatible</option>
                    </>
                  )}
                </select>
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="agent-timeout">
                  Request Timeout (seconds)
                </label>
                <input
                  id="agent-timeout"
                  type="number"
                  min={5}
                  max={300}
                  className="form-input"
                  value={form.request_timeout_sec}
                  onChange={(e) => updateField('request_timeout_sec', e.target.value)}
                />
              </div>

              {form.mode === 'LIVE' ? (
                <>
                  <div className="form-group">
                    <label className="form-label" htmlFor="agent-model">
                      Exact Model ID <span className="required-star">*</span>
                    </label>
                    <input
                      id="agent-model"
                      className="form-input mono"
                      value={form.model_id}
                      onChange={(e) => updateField('model_id', e.target.value)}
                      placeholder="e.g. gpt-4o-mini, claude-3-5-sonnet-latest, gemini-2.0-flash"
                    />
                  </div>

                  {form.provider === 'custom' ? (
                    <div className="form-group">
                      <label className="form-label" htmlFor="agent-base-url">
                        Base URL <span className="required-star">*</span>
                      </label>
                      <input
                        id="agent-base-url"
                        className="form-input mono"
                        value={form.base_url}
                        onChange={(e) => updateField('base_url', e.target.value)}
                        placeholder="https://api.example.com/v1"
                      />
                    </div>
                  ) : null}

                  <div className="form-group">
                    <label className="form-label" htmlFor="cred-mode">
                      Credential Source <span className="required-star">*</span>
                    </label>
                    <select
                      id="cred-mode"
                      className="form-select"
                      value={form.credential_mode}
                      onChange={(e) => updateField('credential_mode', e.target.value)}
                    >
                      <option value="env">Backend Environment Variable (Recommended)</option>
                      <option value="direct">Encrypted Backend Key Entry (requires AGENTSCOPE_ENCRYPTION_KEY)</option>
                    </select>
                  </div>

                  {form.credential_mode === 'env' ? (
                    <div className="form-group">
                      <label className="form-label" htmlFor="cred-ref">
                        Environment Variable <span className="required-star">*</span>
                      </label>
                      <select
                        id="cred-ref"
                        className="form-select mono"
                        value={form.credential_ref}
                        onChange={(e) => updateField('credential_ref', e.target.value)}
                      >
                        {envOptions.map((opt) => (
                          <option key={opt.env_var} value={opt.env_var}>
                            {opt.env_var} ({opt.configured ? 'Configured' : 'Not set in .env'})
                          </option>
                        ))}
                      </select>
                      <span className="form-help">Secrets stay in the backend .env file and are never returned to the browser.</span>
                    </div>
                  ) : (
                    <div className="form-group">
                      <label className="form-label" htmlFor="cred-key">
                        API Key {form.has_stored_key ? '(Stored encrypted — enter to replace)' : '*'}
                      </label>
                      <input
                        id="cred-key"
                        type="password"
                        autoComplete="new-password"
                        className="form-input mono"
                        value={form.api_key}
                        onChange={(e) => updateField('api_key', e.target.value)}
                        placeholder={form.has_stored_key ? '•••••••••••• (leave blank to keep)' : 'sk-...'}
                      />
                    </div>
                  )}
                </>
              ) : null}

              <div className="form-group" style={{ gridColumn: '1 / -1' }}>
                <label className="form-label" htmlFor="agent-instructions">
                  System Instructions {form.mode === 'LIVE' ? <span className="required-star">*</span> : '(Optional for Demo)'}
                </label>
                <textarea
                  id="agent-instructions"
                  className="form-textarea"
                  value={form.system_instructions}
                  onChange={(e) => updateField('system_instructions', e.target.value)}
                  placeholder="Instructions guiding agent tone, reasoning format, and constraints."
                />
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">3. Evaluation Configuration</h2>
                <p className="card-desc">Every agent inherits the shared evaluation rubric by default.</p>
              </div>
            </div>
            <div className="grid grid-2">
              <div className="form-group">
                <label className="form-label" htmlFor="eval-profile">
                  Evaluation Profile <span className="required-star">*</span>
                </label>
                <select
                  id="eval-profile"
                  className="form-select"
                  value={form.evaluation_profile_id}
                  onChange={(e) => updateField('evaluation_profile_id', e.target.value)}
                >
                  {profiles.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} {p.version} {p.is_default ? '(Default)' : ''}
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="eval-mode">
                  Default Evaluation Mode
                </label>
                <select
                  id="eval-mode"
                  className="form-select"
                  value={form.evaluation_mode}
                  onChange={(e) => updateField('evaluation_mode', e.target.value)}
                >
                  <option value="Reference-based">Reference-based (for test cases / expected facts)</option>
                  <option value="Needs review">Needs review (manual review when unreferenced)</option>
                </select>
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 12 }}>
            <Link to="/agents" className="btn btn-ghost">
              Cancel
            </Link>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              <Save size={15} aria-hidden="true" />
              {saving ? 'Saving...' : isEdit ? 'Save Changes' : 'Create Agent'}
            </button>
          </div>
        </form>
      )}
    </AppShell>
  )
}
