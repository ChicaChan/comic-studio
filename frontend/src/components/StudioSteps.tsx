import type { StudioStep } from "../lib/projectFormats";

export function StudioSteps({
  current,
  details,
  onSelect,
  steps,
}: {
  current: StudioStep;
  details: Record<StudioStep, string>;
  onSelect: (step: StudioStep) => void;
  steps: readonly { id: StudioStep; title: string }[];
}) {
  return (
    <nav className="studio-steps" aria-label="创作流程">
      <ol>
        {steps.map(({ id, title }, index) => (
          <li key={id}>
            <button
              type="button"
              aria-current={current === id ? "step" : undefined}
              aria-controls={`studio-${id}`}
              onClick={() => onSelect(id)}
            >
              <span className="studio-step-number" aria-hidden="true">
                {index + 1}
              </span>
              <span>
                <strong>{title}</strong>
                <small>{details[id]}</small>
              </span>
            </button>
          </li>
        ))}
      </ol>
    </nav>
  );
}
