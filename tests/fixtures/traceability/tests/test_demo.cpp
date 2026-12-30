// The fixture's tests; they are parsed, never compiled.
#define TEST_CASE(name) static void Case()

// Verifies: REQ-DEMO-001
TEST_CASE("A reading one step outside the window is \"OutputLow\", "
          "one inside is not") {}

// Verifies: REQ-DEMO-001, REQ-DEMO-002@2
TEST_CASE("A failed reading is zero") {}

TEST_CASE("No requirement names this one") {}
