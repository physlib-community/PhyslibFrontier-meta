// One thing to do: its name, who it is for if not everyone, and how to do it.
export default function Activity({ title, id, who, children }) {
  return (
    <section className="activity" id={id} aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`}>{title}{who && <small>{who}</small>}</h3>
      <div className="guide-text">{children}</div>
    </section>
  );
}
