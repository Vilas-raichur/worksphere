
function StatCard({ stat }) {
  const Icon = stat.icon

  return (
    <article className="stat-card">
      <div className="stat-card-top">
        <span className="stat-label">{stat.label}</span>

        <span className={`stat-icon ${stat.color}`}>
          <Icon size={20} />
        </span>
      </div>

      <div className="stat-value">{stat.value}</div>

      <p className="stat-note">{stat.note}</p>
    </article>
  )
}

export default StatCard
