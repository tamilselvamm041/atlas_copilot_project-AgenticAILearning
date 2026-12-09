// @ts-expect-error Node.js type definitions are not configured in this project.
import { readFileSync } from "node:fs";

type Ticket = {
  id: number;
  title: string;
  priority: string;
  category: string;
};

function parseCsv(content: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let inQuotes = false;

  for (let index = 0; index < content.length; index += 1) {
    const character = content[index];

    if (inQuotes) {
      if (character === '"' && content[index + 1] === '"') {
        field += '"';
        index += 1;
      } else if (character === '"') {
        inQuotes = false;
      } else {
        field += character;
      }
    } else if (character === '"') {
      inQuotes = true;
    } else if (character === ",") {
      row.push(field);
      field = "";
    } else if (character === "\n" || character === "\r") {
      if (character === "\r" && content[index + 1] === "\n") {
        index += 1;
      }
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else {
      field += character;
    }
  }

  if (inQuotes) {
    throw new Error("The tickets CSV has an unterminated quoted field.");
  }
  if (field.length > 0 || row.length > 0) {
    row.push(field);
    rows.push(row);
  }

  return rows;
}

function readTickets(): Ticket[] {
  const csvUrl = new URL("../../data/tickets.csv", import.meta.url);
  const rows = parseCsv(readFileSync(csvUrl, "utf8"));
  const headers = rows[0]?.map((header) => header.replace(/^\uFEFF/, ""));
  if (!headers) {
    throw new Error("The tickets CSV is empty.");
  }

  const column = (name: string): number => {
    const index = headers.indexOf(name);
    if (index < 0) {
      throw new Error(`The tickets CSV is missing the '${name}' column.`);
    }
    return index;
  };

  const idIndex = column("id");
  const titleIndex = column("title");
  const priorityIndex = column("priority");
  const categoryIndex = column("category");

  return rows.slice(1).filter((values) => values.length > 1).slice(0, 5).map((values) => {
    const id = Number(values[idIndex]);
    const title = values[titleIndex];
    const priority = values[priorityIndex];
    const category = values[categoryIndex];

    if (!Number.isInteger(id) || !title || !priority || !category) {
      throw new Error("A ticket row is missing a valid id, title, priority, or category.");
    }

    return { id, title, priority, category };
  });
}

const tickets = readTickets();
if (tickets.length !== 5) {
  throw new Error(`Expected 5 tickets in data/tickets.csv, found ${tickets.length}.`);
}

const originalTickets = JSON.stringify(tickets);

const ticketTitles = tickets.map((ticket) => ticket.title);
const highPriorityTickets = tickets.filter(
  (ticket) => ticket.priority.trim().toLowerCase() === "high",
);
const ticketsByCategory = tickets.reduce<Record<string, number>>((counts, ticket) => {
  counts[ticket.category] = (counts[ticket.category] ?? 0) + 1;
  return counts;
}, {});

if (JSON.stringify(tickets) !== originalTickets) {
  throw new Error("The original tickets array was changed.");
}

console.log("Ticket titles:", ticketTitles);
console.log("High-priority ticket IDs:", highPriorityTickets.map((ticket) => ticket.id));
console.log("Tickets by category:", ticketsByCategory);
console.log("Original tickets array unchanged.");
