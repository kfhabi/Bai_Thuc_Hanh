#pragma once

#include <math.h>
#include <stdint.h>

namespace th2 {

// Chỉ đưa mẫu hợp lệ vào cửa sổ MA5; mẫu lỗi không làm trôi cửa sổ và không biến thành 0.
class MovingAverage5 {
 public:
  void add(float value) {
    if (!isfinite(value)) return;
    if (count_ == 5) sum_ -= values_[index_];
    else ++count_;
    values_[index_] = value;
    sum_ += value;
    index_ = (index_ + 1) % 5;
  }
  bool ready() const { return count_ == 5; }
  float value() const { return ready() ? sum_ / 5.0f : NAN; }

 private:
  float values_[5] = {};
  float sum_ = 0;
  uint8_t count_ = 0;
  uint8_t index_ = 0;
};

class DebouncedButton {
 public:
  explicit DebouncedButton(uint32_t debounceMs) : debounceMs_(debounceMs) {}
  bool update(bool pressed, uint32_t now) {
    if (pressed != raw_) {
      raw_ = pressed;
      changedAt_ = now;
    }
    if (raw_ != stable_ && uint32_t(now - changedAt_) >= debounceMs_) {
      stable_ = raw_;
      if (stable_) return true;
    }
    return false;
  }

 private:
  uint32_t debounceMs_;
  uint32_t changedAt_ = 0;
  bool raw_ = false;
  bool stable_ = false;
};

}  // namespace th2
