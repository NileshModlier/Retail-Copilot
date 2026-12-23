# Model revision

Deterministic router that replaces the keyword planner. This file is not a hosted model call.

1. Reject a question that contains a SQL statement. Do not send that text to a tool.
2. Cite each store when the question names more than one store.
3. Cite each named measure, including a second sales measure, from its own tool call.
4. A question with two tasks calls each tool before the answer.
5. Review questions use topic aggregates. Cite the named topic, the busiest topic, or every topic count.
6. Cite forecast_value for a forecast and the lowest weeks_of_supply for a reorder.
