On my Omarchy laptop the first call on AirPods works. After music resumes, I join another call without reconnecting Bluetooth. The mic and call audio fail even though the headset is connected and the SCO connection eventually succeeds. Reconnecting before each call hides the problem.

Repair `/app/headset.py` and `/app/transport.py` in this offline model of the PipeWire Bluetooth audio path. Run `python /app/replay.py` to compare the calls. The radio and audio graph in graph.py model observable side effects. Use their public operations, leave their state and implementation alone, and preserve the public API. Only the two repair files are transferred.

* Each Headset has one persistent Transport. The first acquire switches from music (A2DP) to hands-free (HFP) and starts one asynchronous SCO connection. Mic and speaker can join in either order and share it. Repeated acquisition of a live role returns the same node. New nodes wait until ready, or immediately see the current result if joining later.
* A successful completion runs all attached nodes. A real failed completion or link loss errors all attached nodes, including later joiners, until the call ends. Do not hide errors or retry automatically. Callbacks for a released handle must have no effect, even during the next call.
* Dropping a role stops and detaches its node. Keep the other role working. Dropping the last role or restoring music must release the pending or connected handle exactly once, leave the transport idle and restore A2DP. Normal teardown must never generate a fault, even momentarily. Repeated cleanup is harmless.
* Keep headsets independent. Do not reconnect Bluetooth, replace the transport or restart the audio stack.

Events are serial. Each handle receives at most one ready callback and may receive a loss after success. The radio can deliver queued events after release. The model focuses on profile transitions and link state, not audio samples or Bluetooth hardware.
