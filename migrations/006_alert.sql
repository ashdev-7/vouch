-- Each problem is told to a person once a day, also when two copies of the app run.
CREATE TABLE alert (
  problem text NOT NULL,
  day     date NOT NULL DEFAULT current_date,
  message text NOT NULL,
  sent    boolean NOT NULL DEFAULT false,
  PRIMARY KEY (problem, day)
);
