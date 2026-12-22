#pragma once

#include <stdint.h>

namespace th6 {

class StartFailureAlarm {
 public:
  explicit StartFailureAlarm(uint8_t threshold)
      : threshold_(threshold == 0 ? 1 : threshold) {}

  bool observeStart(bool eligible, bool running) {
    if (running) {
      reset();
      return false;
    }
    if (!eligible || alarmLatched_) return false;

    if (failures_ < threshold_) ++failures_;
    if (failures_ < threshold_) return false;
    alarmLatched_ = true;
    return true;
  }

  void reset() {
    failures_ = 0;
    alarmLatched_ = false;
  }

 private:
  const uint8_t threshold_;
  uint8_t failures_ = 0;
  bool alarmLatched_ = false;
};

}  // namespace th6
