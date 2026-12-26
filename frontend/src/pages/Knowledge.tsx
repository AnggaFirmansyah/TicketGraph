import { Plus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { api, type Article } from '../api'
import { Badge, Empty, ErrorNotice, Field, Loaded, PageHeader } from '../components/ui'
import { useLoad } from '../hooks'
import { useI18n } from '../i18n'

const CATEGORIES = ['billing', 'security', 'bug', 'how_to', 'order']
type Draft = Omit<Article, 'updated_at'>

function Editor({ article, isNew, onDone }: { article: Draft; isNew: boolean; onDone: (saved: boolean) => void }) {
  const { t, tr, lang } = useI18n()
  const [form, setForm] = useState(article)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const set = (key: keyof Draft) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value })

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await (isNew ? api.createArticle(form) : api.updateArticle(form))
      onDone(true)
    } catch (err) {
      setError(err as Error)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="p-5 space-y-4 bg-[var(--bg-canvas)]">
      {error && <ErrorNotice error={error} />}
      <div className="grid sm:grid-cols-3 gap-4">
        <Field id="kb-id" label={t('article_id')}>
          <input id="kb-id" className="input-field font-mono" required pattern="[A-Z0-9][A-Z0-9\-]{2,39}" disabled={!isNew} value={form.id} onChange={set('id')} />
        </Field>
        <Field id="kb-category" label={t('category')}>
          <select id="kb-category" className="input-field" value={form.category} onChange={set('category')}>
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {tr('c_', c)}
              </option>
            ))}
          </select>
        </Field>
        <Field id="kb-language" label={t('language')}>
          <select id="kb-language" className="input-field" value={form.language} onChange={set('language')}>
            <option value="id">{lang === 'id' ? 'Indonesia' : 'Indonesian'}</option>
            <option value="en">{lang === 'id' ? 'Inggris' : 'English'}</option>
          </select>
        </Field>
      </div>
      <Field id="kb-title" label={t('title')}>
        <input id="kb-title" className="input-field" required minLength={3} maxLength={200} value={form.title} onChange={set('title')} />
      </Field>
      <Field id="kb-body" label={t('body')} hint={t('body_hint')}>
        <textarea id="kb-body" className="input-field" rows={7} required minLength={10} maxLength={8000} aria-describedby="kb-body-hint" value={form.body} onChange={set('body')} />
      </Field>
      <div className="flex gap-3">
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? t('saving') : t('save')}
        </button>
        <button type="button" className="btn-secondary" onClick={() => onDone(false)}>
          {t('cancel')}
        </button>
      </div>
    </form>
  )
}

function DeleteButton({ article, onDeleted, onError }: { article: Article; onDeleted: () => void; onError: (e: Error) => void }) {
  const { t } = useI18n()
  const [asking, setAsking] = useState(false)
  if (!asking)
    return (
      <button type="button" className="btn-ghost text-xs" aria-label={t('delete_named', { name: article.title })} onClick={() => setAsking(true)}>
        {t('delete')}
      </button>
    )
  return (
    <span className="flex items-center gap-1 flex-wrap text-xs">
      {t('delete_sure')}
      <button type="button" autoFocus className="btn-ghost text-xs text-[var(--danger)]" onClick={() => api.deleteArticle(article.id).then(onDeleted, onError)}>
        {t('delete')}
      </button>
      <button type="button" className="btn-ghost text-xs" onClick={() => setAsking(false)}>
        {t('cancel')}
      </button>
    </span>
  )
}

function SearchTest() {
  const { t } = useI18n()
  const [q, setQ] = useState('')
  const [results, setResults] = useState<Awaited<ReturnType<typeof api.searchArticles>> | null>(null)
  const [error, setError] = useState<Error | null>(null)
  return (
    <section className="panel p-5 space-y-3">
      <form
        className="flex items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          setError(null)
          api.searchArticles(q).then(setResults, setError)
        }}
      >
        <div className="flex-1">
          <Field id="kb-search" label={t('kb_try')}>
            <input id="kb-search" className="input-field" required placeholder={t('kb_try_hint')} value={q} onChange={(e) => setQ(e.target.value)} />
          </Field>
        </div>
        <button type="submit" className="btn-secondary">
          {t('try')}
        </button>
      </form>
      {error && <ErrorNotice error={error} />}
      {results && (
        <ol className="space-y-2 text-sm" aria-live="polite">
          {results.length === 0 && <li className="text-[var(--ink-muted)]">{t('kb_none')}</li>}
          {results.map((r) => (
            <li key={r.id} className="panel-recessed p-3">
              <strong>{r.title}</strong> <span className="font-mono text-xs text-[var(--ink-muted)]">{r.id}</span>
              <p className="text-xs text-[var(--ink-muted)] mt-1">{r.summary}</p>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

export function KnowledgePage({ admin }: { admin: boolean }) {
  const { t, tr } = useI18n()
  const list = useLoad(api.articles, [])
  const [editing, setEditing] = useState<string | null>(null) // article id, or '' for a new one
  const [error, setError] = useState<Error | null>(null)
  const done = (saved: boolean) => {
    setEditing(null)
    if (saved) void list.reload()
  }
  return (
    <div className="space-y-5">
      <PageHeader
        title={t('knowledge_title')}
        sub={admin ? t('kb_sub') : `${t('kb_sub')} ${t('read_only')}`}
        action={
          admin && (
            <button type="button" className="btn-primary" onClick={() => setEditing('')}>
              <Plus className="w-4 h-4" aria-hidden="true" />
              {t('add_article')}
            </button>
          )
        }
      />
      <SearchTest />
      {error && <ErrorNotice error={error} />}
      {editing === '' && (
        <div className="panel overflow-hidden">
          <Editor isNew article={{ id: '', title: '', category: 'how_to', language: 'id', body: '' }} onDone={done} />
        </div>
      )}
      <Loaded state={list}>
        {(articles) => (
          <div className="panel overflow-hidden">
            {articles.length === 0 && <Empty title={t('kb_empty')} />}
            <ul className="divide-y divide-[var(--border)]">
              {articles.map((a) => (
                <li key={a.id}>
                  {editing === a.id ? (
                    <Editor isNew={false} article={a} onDone={done} />
                  ) : (
                    <div className="px-5 py-3.5 flex flex-wrap items-start justify-between gap-2">
                      <details className="min-w-0 flex-1 basis-64">
                        <summary className="cursor-pointer text-sm font-semibold py-1">{a.title}</summary>
                        <p className="text-sm whitespace-pre-wrap text-[var(--ink-muted)] mt-2">{a.body}</p>
                      </details>
                      <span className="flex items-center gap-1.5 flex-wrap">
                        <Badge tone="muted">{tr('c_', a.category)}</Badge>
                        <Badge tone="muted">{a.language.toUpperCase()}</Badge>
                        {admin && (
                          <>
                            <button type="button" className="btn-ghost text-xs" aria-label={t('edit_named', { name: a.title })} onClick={() => setEditing(a.id)}>
                              {t('edit')}
                            </button>
                            <DeleteButton article={a} onDeleted={list.reload} onError={setError} />
                          </>
                        )}
                      </span>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
      </Loaded>
    </div>
  )
}
