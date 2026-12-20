#pragma once

#include <stdint.h>

namespace th3 {

enum class State { Stopped, Running, Resting, Fault };

inline const char *stateName(State state) {
  switch (state) {
    case State::Stopped: return "STOPPED";
    case State::Running: return "RUNNING";
    case State::Resting: return "RESTING";
    case State::Fault: return "FAULT";
  }
  return "UNKNOWN";
}

// Máy trạng thái an toàn: STOPPED / RUNNING / RESTING / FAULT.
// Lỗi đầu vào và lệnh dừng luôn được ưu tiên cao nhất, đảm bảo đầu ra về mức an toàn.
class Controller {
 public:
  explicit Controller(uint32_t timeoutMs = 5000, uint32_t restMs = 6000)
      : state_(State::Stopped), reason_("boot"), timeoutMs_(timeoutMs),
        restMs_(restMs), runStartedMs_(0), restStartedMs_(0) {}

  State state() const { return state_; }
  const char *reason() const { return reason_; }
  bool running() const { return state_ == State::Running; }
  uint32_t timeoutMs() const { return timeoutMs_; }
  void setTimeoutMs(uint32_t timeoutMs) {
    if (timeoutMs >= 3000 && timeoutMs <= 300000) timeoutMs_ = timeoutMs;
  }
  uint32_t restMs() const { return restMs_; }
  void setRestMs(uint32_t restMs) {
    if (restMs <= 300000) restMs_ = restMs;
  }

  void update(uint32_t nowMs, bool start, bool stop, bool inputValid,
              bool resetFault, bool networkReady = true, bool configuring = false) {
    if (!inputValid) {
      setState(State::Fault, "input_invalid");
      return;
    }

    if (state_ == State::Fault) {
      if (resetFault) setState(State::Stopped, "fault_reset");
      return;
    }

    if (state_ == State::Running) {
      if (stop) enterRest(nowMs, "stop");
      else if (configuring) setState(State::Stopped, "configuring");
      else if (!networkReady) setState(State::Stopped, "network_unavailable");
      else if (uint32_t(nowMs - runStartedMs_) >= timeoutMs_) {
        enterRest(nowMs, "timeout");
      }
      return;
    }

    if (state_ == State::Resting) {
      if (stop) setState(State::Stopped, "stop");
      else if (resetFault) return;
      else if (uint32_t(nowMs - restStartedMs_) >= restMs_)
        setState(State::Stopped, "rest_complete");
      return;
    }

    if (stop) {
      reason_ = "stop";
      return;
    }
    if (resetFault) return;
    if (configuring) {
      if (start) reason_ = "configuring";
      return;
    }
    if (!networkReady) {
      if (start) reason_ = "network_unavailable";
      return;
    }
    if (start) {
      runStartedMs_ = nowMs;
      setState(State::Running, "start");
    }
  }

 private:
  void enterRest(uint32_t nowMs, const char *reason) {
    if (restMs_ > 0) {
      restStartedMs_ = nowMs;
      setState(State::Resting, reason);
    } else {
      setState(State::Stopped, reason);
    }
  }

  void setState(State next, const char *reason) {
    state_ = next;
    reason_ = reason;
  }

  State state_;
  const char *reason_;
  uint32_t timeoutMs_;
  uint32_t restMs_;
  uint32_t runStartedMs_;
  uint32_t restStartedMs_;
};

}  // namespace th3
