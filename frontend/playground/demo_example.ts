const appName: string = "Atlas Support";
const priorityLevels: string[] = ["low", "medium", "high"];

let openTickets: number = 3;
console.log(`${appName} has ${openTickets} open tickets.`);

openTickets += 1;
console.log(`After a new ticket arrives: ${openTickets} open tickets.`);
console.log(`Supported priorities: ${priorityLevels.join(", ")}`);
