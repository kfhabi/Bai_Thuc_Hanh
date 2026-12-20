#if defined(TH10_NODE02_DEEPSLEEP)
#include "../../../TH9/firmware/src/deep_sleep_node.cpp"
#elif defined(TH10_NODE02_BUFFER)
#include "../../../TH9/firmware/src/buffer_node.cpp"
#else
#include <Wire.h>
#include "../../../TH6/firmware/src/main.cpp"
#endif
