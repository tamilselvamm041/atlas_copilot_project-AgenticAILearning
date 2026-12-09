type Message =
  | { role: "user"; text: string }
  | { role: "assistant"; text: string }
  | { role: "error"; detail: string; retryable: boolean };

function preview(message: Message): string {
  switch (message.role) {
    case "user":
    case "assistant":
      return message.text;
    case "error":
      return `Failed: ${message.detail}`;
  }
}

const messages: Message[] = [
  { role: "user", text: "VPN drops" },
  { role: "assistant", text: "Restart the VPN client and try again." },
  { role: "error", detail: "Model timed out", retryable: true },
];

console.log(messages.map(preview));

// Try it: add { role: "system"; text: string } to Message, then handle it
// in preview. TypeScript reports the missing return path until you do.
