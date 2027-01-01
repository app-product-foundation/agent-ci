# Operations

- The API runs as four instances behind a load balancer. Each deploy replaces them.
- The sign-up provider calls `POST /webhooks/signup`. It sends an event again, with the same `event.id`, until it
  gets a 2xx answer within 5 seconds.
- Creating the workspace of a new customer takes 2 to 8 seconds.
