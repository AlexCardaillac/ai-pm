import { useUsage } from './queries.ts'

/** Settings section: today's model requests, so free-tier limits are visible. */
export function UsagePanel() {
  const usage = useUsage()
  const data = usage.data

  return (
    <div className="flex flex-col gap-2 text-sm">
      <h2 className="font-display text-2xl font-normal">Assistant usage today</h2>
      {usage.isError && <p className="text-danger">Couldn't load usage. {usage.error.message}</p>}
      {data && (
        <>
          <p data-testid="planning-usage">
            Planning model: {data.planning_used} of {data.planning_quota} requests
          </p>
          <ul className="flex flex-col gap-1 text-muted">
            {Object.entries(data.model_calls).map(([model, calls]) => (
              <li key={model}>
                {model}: {calls} {calls === 1 ? 'request' : 'requests'}
              </li>
            ))}
          </ul>
          <p className="text-muted">
            {data.runs} {data.runs === 1 ? 'answer' : 'answers'} · {data.input_tokens + data.output_tokens} tokens
          </p>
        </>
      )}
    </div>
  )
}
