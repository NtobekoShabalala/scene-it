// Incremental reader for the matcher's server-sent events (docs/api.md, POST /query).
// Each event is "event: <name>\ndata: <one line of JSON>\n\n". Network chunks can split
// an event anywhere, so text is buffered until a blank line ends the event.

export interface SseEvent {
  event: string;
  data: unknown;
}

const EVENT_SEPARATOR = "\n\n";

function parseBlock(block: string): SseEvent | null {
  let event = "message";
  let data = "";
  for (const line of block.split("\n")) {
    const colon = line.indexOf(":");
    if (colon <= 0) continue;
    const field = line.slice(0, colon);
    const value = line.slice(colon + 1).replace(/^ /, "");
    if (field === "event") event = value;
    else if (field === "data") data = data ? `${data}\n${value}` : value;
  }
  if (!data) return null;
  return { event, data: JSON.parse(data) };
}

export class SseParser {
  private buffer = "";

  /** Feed a chunk of text; returns the events it completed, in order. */
  push(chunk: string): SseEvent[] {
    this.buffer += chunk.replace(/\r\n/g, "\n");
    const events: SseEvent[] = [];
    let end: number;
    while ((end = this.buffer.indexOf(EVENT_SEPARATOR)) >= 0) {
      const block = this.buffer.slice(0, end);
      this.buffer = this.buffer.slice(end + EVENT_SEPARATOR.length);
      const parsed = parseBlock(block);
      if (parsed) events.push(parsed);
    }
    return events;
  }
}
