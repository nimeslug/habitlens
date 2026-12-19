import { type FormEvent, useState } from 'react'
import { type AgentAnswer, askAgent } from './api.ts'

const EXAMPLES = [
  'Mart ayında en çok hangi alışkanlığı yaptım?',
  'En uzun serim hangi alışkanlıkta?',
  'Az uyuduğum günlerde hangi alışkanlıklarım düşüyor?',
]

// Ajana soru sorma sayfası: cevap ve cevabın dayandığı araç çağrıları.
export function AskPage() {
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<AgentAnswer | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault() // formun sayfayı yeniden yüklemesini engelle
    setBusy(true)
    setError(null)
    setResult(null)
    try {
      setResult(await askAgent(question.trim()))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <h2>Sor</h2>
      <form className="ask" onSubmit={submit}>
        <input
          aria-label="Soru"
          value={question}
          maxLength={500}
          placeholder="Verine bir soru sor…"
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button type="submit" disabled={busy || question.trim() === ''}>
          {busy ? 'Düşünüyor…' : 'Gönder'}
        </button>
      </form>
      <p className="examples">
        Örnekler:{' '}
        {EXAMPLES.map((example) => (
          <button key={example} type="button" className="link" onClick={() => setQuestion(example)}>
            {example}
          </button>
        ))}
      </p>
      {error && <p role="alert">{error}</p>}
      {result && <AnswerView result={result} />}
    </>
  )
}

function AnswerView({ result }: { result: AgentAnswer }) {
  return (
    <section className="answer">
      <p className="answer-text">{result.answer}</p>
      {!result.finished && (
        <p className="warning">Ajan adım sınırına geldi; cevap eksik olabilir.</p>
      )}
      <details>
        <summary>
          Kullanılan araçlar ({result.steps.length}) · {result.seconds} sn
        </summary>
        <ul className="steps">
          {result.steps.map((step, i) => (
            <li key={i} className={step.error ? 'error' : undefined}>
              {step.error ? '✗' : '→'} {step.tool}({JSON.stringify(step.arguments)})
            </li>
          ))}
        </ul>
      </details>
    </section>
  )
}
