import { useEffect, useState } from "react";
import { api } from "../api";
import { errorText, useToast } from "../components/ui";

type MessageText = {
  key: string;
  file: string;
  title: string;
  when: string;
  buttons: string;
  blocks: string[];
  variables: string[];
};

// Все тексты бота из personal_docs/messages — только просмотр.
export function Messages() {
  const toast = useToast();
  const [items, setItems] = useState<MessageText[] | null>(null);
  const [q, setQ] = useState("");
  useEffect(() => {
    api<{ items: MessageText[] }>("/api/messages")
      .then((r) => setItems(r.items))
      .catch((e) => toast(errorText(e), "error"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const needle = q.trim().toLowerCase();
  const visible = (items || []).filter(
    (m) => !needle || `${m.key} ${m.file} ${m.title} ${m.when} ${m.blocks.join(" ")}`.toLowerCase().includes(needle),
  );
  return (
    <div className="page">
      <h1>Тексты сообщений бота</h1>
      <p className="muted">
        Источник — <code>personal_docs/messages/</code>: одно сообщение — один файл. Те же тексты видны там, где они
        используются: в напоминаниях («Текст бота по умолчанию») и в карточке рассылки («Сообщение бота»).
      </p>
      <div className="toolbar">
        <input className="search" type="search" placeholder="Поиск по тексту, названию, номеру" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="spacer" />
        <span className="muted">Всего: {items ? items.length : "…"}</span>
      </div>
      {visible.map((m) => (
        <details key={m.file} className="message-text">
          <summary>
            <b>{m.key}</b> · {m.title} <span className="muted small">{m.file}</span>
          </summary>
          {m.when && <p className="muted small">Когда: {m.when}</p>}
          {m.buttons && <p className="muted small">Кнопки: {m.buttons}</p>}
          {m.blocks.map((block, i) => (
            <pre className="message-block" key={i}>
              {block}
            </pre>
          ))}
          {m.variables.length > 0 && (
            <p className="muted small">Подстановки: {m.variables.map((v) => `{{${v}}}`).join(", ")}</p>
          )}
        </details>
      ))}
      {items && !visible.length && <p className="muted">Ничего не найдено</p>}
    </div>
  );
}
