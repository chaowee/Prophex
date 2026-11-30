/** 一行的标签↔值。右栏所有 key-value 行共用这一套语法。 */
type LevelRow = { label: string; value: string };

export function LevelRows({ rows }: { rows: LevelRow[] }) {
  return (
    <dl className="report-page__level-rows">
      {rows.map((row) => (
        <div key={`${row.label}-${row.value}`}>
          <dt>{row.label}</dt>
          <dd>{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}
