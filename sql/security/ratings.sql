-- Reviewer scores for a trace. The user utterance is not a column.

CREATE TABLE IF NOT EXISTS retail.ops.turn_rating (
  trace_id STRING NOT NULL,
  dimension STRING NOT NULL,
  score INT NOT NULL,
  note STRING,
  rated_at TIMESTAMP NOT NULL
);
