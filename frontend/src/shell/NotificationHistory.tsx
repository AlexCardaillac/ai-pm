import { Link } from 'react-router'

import { statusLabel, useNotificationHistory } from './notifications.ts'

const when = new Intl.DateTimeFormat(undefined, { weekday: 'short', hour: '2-digit', minute: '2-digit' })

/** Settings section: the last 20 notifications and what happened to each. */
export function NotificationHistory() {
  const history = useNotificationHistory()
  return (
    <section aria-labelledby="history-heading" className="flex flex-col gap-2 text-sm">
      <h2 id="history-heading" className="font-semibold">
        Recent notifications
      </h2>
      {history.isError && <p className="text-red-600">Couldn't load them. {history.error.message}</p>}
      {history.isSuccess && history.data.length === 0 && <p className="text-zinc-500">None yet.</p>}
      <ul className="flex flex-col divide-y divide-zinc-200 dark:divide-zinc-800">
        {history.data?.map((item) => (
          <li key={item.id} data-status={item.status} className="py-2">
            <Link to={item.url} className="flex flex-col gap-0.5">
              <span className="flex justify-between gap-2">
                <span className="truncate font-medium">{item.title}</span>
                <time dateTime={item.created_at} className="shrink-0 text-zinc-500">
                  {when.format(new Date(item.created_at))}
                </time>
              </span>
              <span className={item.status === 'failed' ? 'text-red-600' : 'text-zinc-500'}>
                {statusLabel(item)}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}
