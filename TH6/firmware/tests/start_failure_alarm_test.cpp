#include "../src/start_failure_alarm.h"

#include <cassert>

int main() {
  th6::StartFailureAlarm alarm(2);

  assert(!alarm.observeStart(true, false));
  assert(!alarm.observeStart(false, false));
  assert(alarm.observeStart(true, false));
  assert(!alarm.observeStart(true, false));

  assert(!alarm.observeStart(false, false));
  assert(!alarm.observeStart(true, true));
  assert(!alarm.observeStart(true, false));
  assert(alarm.observeStart(true, false));

  alarm.reset();
  assert(!alarm.observeStart(true, false));
  assert(alarm.observeStart(true, false));
}
