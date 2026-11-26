# Host-side unit tests for the portable firmware core (firmware/node/src/hs_core).
#   make test        build and run the unit tests
#   make tools       build bin/detect_csv (used by the Python cross-check)
CXX ?= g++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -Werror -Wshadow -Wconversion -Wno-sign-conversion
CORE := ../node/src/hs_core
CORE_SRC := $(CORE)/cmj_detector.cpp
TEST_SRC := test_main.cpp test_detector.cpp test_formats.cpp
HEADERS := $(wildcard $(CORE)/*.h) mini_test.h synthetic.h

.PHONY: test tools clean

test: bin/hs_core_tests
	./bin/hs_core_tests

tools: bin/detect_csv

bin/hs_core_tests: $(TEST_SRC) $(CORE_SRC) $(HEADERS)
	@mkdir -p bin
	$(CXX) $(CXXFLAGS) -o $@ $(TEST_SRC) $(CORE_SRC)

bin/detect_csv: detect_csv.cpp $(CORE_SRC) $(HEADERS)
	@mkdir -p bin
	$(CXX) $(CXXFLAGS) -o $@ detect_csv.cpp $(CORE_SRC)

clean:
	rm -rf bin
