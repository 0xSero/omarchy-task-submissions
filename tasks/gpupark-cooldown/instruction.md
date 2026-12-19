# The resident model comes back during a render

On my Omarchy workstation a speech request can finish just as a render is
queued. Sometimes the model starts on top of the render. Other times it stays
parked all afternoon. Repair /app/broker.py and /app/admission.py. The user
service is simulated with a recorded clock and free memory samples. No CUDA,
real timers or processes are needed. Try python broker.py < trace.json.

Keep replay(events) and the JSON stdin/stdout CLI. Start each replay with the
baseline running and no jobs. Input rows are in order, with nondecreasing
integer seconds. Output an ordered list of [time, action, id] rows. Baseline
actions use the ID "baseline".

* [t,"submit",id,need,priority,wait] queues a unique job. Integers need and
  wait are positive. Whenever submissions or other events leave work queued,
  park the baseline once if running ("park"). Parking is asynchronous.
* [t,"free",MiB] is the only opportunity to "grant" a job. If no job owns
  the GPU, grant the highest priority waiting job that fits, oldest submission
  first on ties. A free sample is valid only in this event.
* [t,"finish",id] releases only the matching active grant ("release").
  [t,"cancel",id] releases an active job or removes a waiting one ("cancel").
  Ignore stale notifications. Grants never time out.
* Before processing EACH event, time out waiting jobs at or past their
  submission time plus wait. Route them to "cpu" once in submission order.
  Then process the event, then handle idle restoration.
* When parked with no owner or waiters, begin an eight-second cooldown at
  the first observed idle event. Work cancels it. On the first event at or
  beyond that deadline still idle, "restore" once. A new submission on
  that exact tick wins. A [t,"tick"] just runs the clock. Never extrapolate
  beyond the final event. Do not mutate the recording.
