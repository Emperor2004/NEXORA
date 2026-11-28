type StatCardProps = {
  label: string
  value: string | number
  caption: string
}

export function StatCard({ label, value, caption }: StatCardProps) {
  return (
    <div className="stat">
      <span>{label}</span>
      <b>{value}</b>
      <small>{caption}</small>
    </div>
  )
}

