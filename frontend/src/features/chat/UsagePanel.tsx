import { useUsage } from './queries.ts'

/** Settings section: today's model requests, so free-tier limits are visible. */
export function UsagePanel() {
  const usage = useUsage()
  const data = usage.data

  return (
    <div className="flex flex-col gap-2 text-sm">
      <h2 className="font-semibold">Assistant usage today</h2>
      {usage.isError && <p className="text-red-600">Couldn't load usage. {usage.error.message}</p>}
      {data && (
        <>
          <p data-testid="planning-usage">
            Planning model: {data.planning_used} of {data.planning_quota} requests
          </p>
          <ul className="flex flex-col gap-1 text-zinc-600 dark:text-zinc-400">
            {Object.entries(data.model_calls).map(([model, calls]) => (
              <li key={model}>
                {model}: {calls} {calls === 1 ? 'request' : 'requests'}
              </li>
            ))}
          </ul>
          <p className="text-zinc-500">
            {data.runs} {data.runs === 1 ? 'answer' : 'answers'} · {data.input_tokens + data.output_tokens} tokens
          </p>
        </>
      )}
    </div>
  )
}
