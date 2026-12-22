import { useState } from "react";
import { matches } from "./api";
export type Option = { id: string; label: string; keywords?: string };
type Props = {
  id: string;
  label: string;
  placeholder: string;
  options: Option[];
  value: string;
  change: (id: string) => void;
};
export default function Picker({
  id,
  label,
  placeholder,
  options,
  value,
  change,
}: Props) {
  const [query, set] = useState(""),
    [focused, focus] = useState(false),
    [index, move] = useState(0);
  const chosen = options.find((o) => o.id === value);
  const results = options.filter((o) =>
    matches(o.label + " " + (o.keywords ?? ""), query),
  );
  const open = focused && query.trim().length >= 2;
  function pick(item: Option) {
    change(item.id);
    set("");
    focus(false);
    move(0);
  }
  return (
    <div
      className="selector"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          focus(false);
          move(0);
        }
      }}
    >
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-controls={id + "-lista"}
        aria-autocomplete="list"
        aria-activedescendant={
          open && results[index] ? id + "-" + index : undefined
        }
        autoComplete="off"
        type="search"
        placeholder={placeholder}
        value={chosen?.label ?? query}
        onFocus={(e) => {
          focus(true);
          e.target.select();
        }}
        onClick={(e) => {
          if (chosen) e.currentTarget.select();
        }}
        onChange={(e) => {
          set(e.target.value);
          focus(true);
          move(0);
          if (value) change("");
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            if (open && results[index]) pick(results[index]);
          }
          if (e.key === "Escape") {
            e.preventDefault();
            focus(false);
          }
          if (open && ["ArrowUp", "ArrowDown"].includes(e.key)) {
            e.preventDefault();
            const next = Math.max(
              0,
              Math.min(
                results.length - 1,
                index + (e.key === "ArrowUp" ? -1 : 1),
              ),
            );
            move(next);
            document
              .getElementById(id + "-" + next)
              ?.scrollIntoView({ block: "nearest" });
          }
        }}
      />
      {open && (
        <div id={id + "-lista"} role="listbox" aria-label={label}>
          {results.map((item, i) => (
            <button
              type="button"
              key={item.id}
              tabIndex={-1}
              role="option"
              aria-selected={index === i}
              id={id + "-" + i}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => pick(item)}
            >
              {item.label}
            </button>
          ))}
          {!results.length && <span>Sin coincidencias</span>}
        </div>
      )}
      {focused && !chosen && query.trim().length < 2 && (
        <small>Escribí al menos dos caracteres.</small>
      )}
    </div>
  );
}
export function Multi({
  values,
  update,
  ...props
}: Omit<Props, "value" | "change"> & {
  values: string[];
  update: (ids: string[]) => void;
}) {
  return (
    <>
      <Picker
        {...props}
        value=""
        options={props.options.filter((o) => !values.includes(o.id))}
        change={(id) => {
          if (id) update([...values, id]);
        }}
      />
      <div className="elegidas">
        {values.map((id) => (
          <button
            type="button"
            key={id}
            onClick={() => update(values.filter((v) => v !== id))}
          >
            {props.options.find((o) => o.id === id)?.label ?? id} ×
          </button>
        ))}
      </div>
    </>
  );
}
