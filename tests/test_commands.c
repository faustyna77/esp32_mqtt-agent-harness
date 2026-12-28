#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>

static int i2c_write_calls;
static int i2c_read_calls;
static int i2c_last_sda = -1;
static int i2c_last_scl = -1;
static int i2c_last_address = -1;
static int i2c_last_register = -1;
static int i2c_last_frequency = -1;
static uint8_t i2c_last_data[128];
static size_t i2c_last_length;

static bool __attribute__((unused)) i2c_write_bytes(int sda, int scl, int address, int reg, int frequency,
                            const uint8_t *data, size_t length) {
    ++i2c_write_calls;
    i2c_last_sda = sda;
    i2c_last_scl = scl;
    i2c_last_address = address;
    i2c_last_register = reg;
    i2c_last_frequency = frequency;
    i2c_last_length = length;
    memcpy(i2c_last_data, data, length);
    return true;
}

static bool __attribute__((unused)) i2c_read_bytes(int sda, int scl, int address, int reg, int frequency,
                           uint8_t *data, size_t length) {
    ++i2c_read_calls;
    i2c_last_sda = sda;
    i2c_last_scl = scl;
    i2c_last_address = address;
    i2c_last_register = reg;
    i2c_last_frequency = frequency;
    i2c_last_length = length;
    for (size_t i = 0; i < length; ++i) data[i] = (uint8_t)(0xA0 + i);
    return true;
}

#define FIRMWARE_COMMAND_TEST
#include "../src/main.c"

static int led = 0, writes = 0, scheduled_pin = -1, scheduled_duration = -1;
static bool timers_available = true, driver_ok = true;
static bool storage_ok = true;
static int64_t fake_now;
static int levels[40], digital_input = 1, analog_input = 2048;
static char *stored[MAX_PROGRAMS];

static int64_t runtime_milliseconds(void) { return fake_now; }
static bool store_program(int slot, const char *json) {
    if (!storage_ok) return false;
    free(stored[slot]);
    stored[slot] = NULL;
    if (json) {
        stored[slot] = malloc(strlen(json) + 1);
        assert(stored[slot]);
        strcpy(stored[slot], json);
    }
    return true;
}
static char *load_program(int slot) {
    if (!stored[slot]) return NULL;
    char *copy = malloc(strlen(stored[slot]) + 1);
    assert(copy);
    strcpy(copy, stored[slot]);
    return copy;
}

static bool can_schedule_output(int pin, int duration) {
    (void)pin;
    return duration == 0 || timers_available;
}
static void clear_timed_output(int pin) { scheduled_pin = pin; scheduled_duration = 0; }
static void schedule_output(int pin, int duration) { scheduled_pin = pin; scheduled_duration = duration; }
static bool set_digital_output(int pin, bool high) {
    ++writes;
    if (driver_ok && pin == LED_PIN) led = high;
    if (driver_ok) levels[pin] = high;
    return driver_ok;
}
static bool set_pwm_output(int pin, int duty) {
    if (driver_ok) levels[pin] = duty;
    ++writes;
    return driver_ok;
}
static bool read_digital_input(int pin, int *value) {
    (void)pin;
    *value = digital_input;
    return driver_ok;
}
static bool read_analog_input(int pin, int *value) {
    (void)pin;
    *value = analog_input;
    return driver_ok;
}
static int read_led_state(void) { return led; }

static void install_fixture(const char *path) {
    FILE *file = fopen(path, "rb");
    assert(file);
    char json[MAX_PROGRAM_JSON + 1];
    size_t length = fread(json, 1, MAX_PROGRAM_JSON, file);
    fclose(file);
    json[length] = '\0';
    cJSON *object = cJSON_Parse(json);
    assert(object);
    assert(!save_program_definition(object));
    cJSON_Delete(object);
}

static cJSON *run(const char *payload, bool success) {
    char *output = execute_command(payload, strlen(payload));
    assert(output);
    cJSON *response = cJSON_Parse(output);
    cJSON_free(output);
    assert(response);
    assert(cJSON_IsTrue(cJSON_GetObjectItem(response, "success")) == success);
    return response;
}

static void test_parse_device_config(void) {
    DeviceConfig config;
    assert(parse_device_config("{\"wifi_ssid\":\"Dom\",\"wifi_password\":\"a b\","
                               "\"mqtt_host\":\"broker\",\"mqtt_port\":8883}", &config));
    assert(!strcmp(config.wifi_ssid, "Dom") && !strcmp(config.wifi_password, "a b"));
    assert(!strcmp(config.mqtt_user, "") && config.mqtt_port == 8883);
    assert(!parse_device_config("{\"wifi_ssid\":\"\",\"mqtt_host\":\"b\",\"mqtt_port\":1}", &config));
    assert(!parse_device_config("{\"wifi_ssid\":\"a\",\"mqtt_host\":\"b\",\"mqtt_port\":70000}", &config));
    assert(!parse_device_config("{\"wifi_ssid\":\"a\",\"mqtt_host\":\"b\"}", &config));
    assert(!parse_device_config("{\"wifi_ssid\":\"123456789012345678901234567890123\","
                               "\"mqtt_host\":\"b\",\"mqtt_port\":1}", &config));
    assert(!parse_device_config("not json", &config));
}

static void test_form_value(void) {
    const char *body = "wifi_ssid=Dom+2&wifi_pass=a%40b%21%23%26%3D%2B+c&mqtt_user=&bad=%4&nul=a%00b";
    char out[16];
    assert(form_value(body, "wifi_ssid", out, sizeof(out)) && !strcmp(out, "Dom 2"));
    assert(form_value(body, "wifi_pass", out, sizeof(out)) && !strcmp(out, "a@b!#&=+ c"));
    assert(form_value(body, "mqtt_user", out, sizeof(out)) && !strcmp(out, ""));
    assert(!form_value(body, "ssid", out, sizeof(out)));
    assert(!form_value(body, "bad", out, sizeof(out)));
    assert(!form_value(body, "nul", out, sizeof(out)));
    assert(!form_value(body, "wifi_ssid", out, 5));
    assert(form_value(body, "wifi_ssid", out, 6));
}

int main(void) {
    test_form_value();
    test_parse_device_config();
    cJSON *result = run("{\"command_id\":\"abc-123\",\"action\":\"led_on\"}", true);
    assert(!strcmp(cJSON_GetObjectItem(result, "command_id")->valuestring, "abc-123"));
    assert(!strcmp(cJSON_GetObjectItem(result, "led")->valuestring, "on"));
    assert(!strcmp(cJSON_GetObjectItem(result, "state")->valuestring, "high"));
    cJSON_Delete(result);
    result = run("{\"action\":\"get_led_state\"}", true);
    assert(cJSON_GetObjectItem(result, "value")->valueint == 1);
    cJSON_Delete(result);
    cJSON_Delete(run("{\"action\":\"led_off\"}", true));
    assert(led == 0);
    cJSON_Delete(run("{\"action\":\"digital_write\",\"pin\":25,\"state\":\"high\",\"duration_seconds\":10}", true));
    assert(scheduled_pin == 25 && scheduled_duration == 10);
    result = run("{\"action\":\"pwm_write\",\"pin\":26,\"duty\":128,\"duration_seconds\":5}", true);
    assert(cJSON_GetObjectItem(result, "value")->valueint == 128);
    assert(cJSON_GetObjectItem(result, "duration_seconds")->valueint == 5);
    cJSON_Delete(result);
    result = run("{\"action\":\"digital_read\",\"pin\":34}", true);
    assert(cJSON_GetObjectItem(result, "value")->valueint == 1);
    cJSON_Delete(result);
    result = run("{\"action\":\"analog_read\",\"pin\":39}", true);
    assert(cJSON_GetObjectItem(result, "value")->valueint == 2048);
    cJSON_Delete(result);
    result = run("{\"action\":\"i2c_write\",\"sda_pin\":25,\"scl_pin\":26,\"address\":118,\"register\":32,\"data\":[104,1],\"frequency_hz\":400000}", true);
    assert(i2c_write_calls == 1);
    assert(i2c_last_sda == 25 && i2c_last_scl == 26 && i2c_last_address == 118);
    assert(i2c_last_register == 32 && i2c_last_frequency == 400000);
    assert(i2c_last_length == 2 && i2c_last_data[0] == 104 && i2c_last_data[1] == 1);
    cJSON_Delete(result);
    result = run("{\"action\":\"i2c_read\",\"sda_pin\":25,\"scl_pin\":26,\"address\":118,\"register\":250,\"length\":3}", true);
    assert(i2c_read_calls == 1);
    assert(i2c_last_frequency == 100000 && i2c_last_length == 3);
    cJSON *read_data = cJSON_GetObjectItem(result, "data");
    assert(cJSON_IsArray(read_data) && cJSON_GetArraySize(read_data) == 3);
    assert(cJSON_GetArrayItem(read_data, 0)->valueint == 0xA0);
    assert(cJSON_GetArrayItem(read_data, 2)->valueint == 0xA2);
    cJSON_Delete(result);

    const char *invalid[] = {
        "{\"action\":\"digital_write\",\"pin\":6,\"state\":\"high\"}",
        "{\"action\":\"digital_write\",\"pin\":25.5,\"state\":\"high\"}",
        "{\"action\":\"digital_write\",\"pin\":true,\"state\":\"high\"}",
        "{\"action\":\"digital_write\",\"pin\":\"25\",\"state\":\"high\"}",
        "{\"action\":\"digital_write\",\"pin\":25,\"state\":\"invalid\"}",
        "{\"action\":\"digital_write\",\"pin\":25,\"state\":\"high\",\"duration_seconds\":-1}",
        "{\"action\":\"digital_write\",\"pin\":25,\"state\":\"high\",\"duration_seconds\":3601}",
        "{\"action\":\"digital_write\",\"pin\":25,\"state\":\"high\",\"duration_seconds\":0.5}",
        "{\"action\":\"pwm_write\",\"pin\":26,\"duty\":256}",
        "{\"action\":\"pwm_write\",\"pin\":26,\"duty\":-1}",
        "{\"action\":\"pwm_write\",\"pin\":26,\"duty\":true}",
        "{\"action\":\"analog_read\",\"pin\":25}",
        "{\"action\":\"digital_read\",\"pin\":2}",
        "{\"action\":\"unknown\"}"
    };
    int previous_writes = writes;
    for (size_t i = 0; i < sizeof(invalid) / sizeof(invalid[0]); ++i) {
        result = run(invalid[i], false);
        assert(cJSON_IsString(cJSON_GetObjectItem(result, "error")));
        cJSON_Delete(result);
    }
    assert(writes == previous_writes);

    timers_available = false;
    cJSON_Delete(run("{\"action\":\"digital_write\",\"pin\":25,\"state\":\"high\",\"duration_seconds\":1}", false));
    assert(writes == previous_writes);
    // A persistent output must still be possible when every timer is occupied.
    cJSON_Delete(run("{\"action\":\"digital_write\",\"pin\":25,\"state\":\"low\",\"duration_seconds\":null}", true));
    assert(scheduled_duration == 0);
    driver_ok = false;
    cJSON_Delete(run("{\"action\":\"led_on\"}", false));
    cJSON_Delete(run("{\"action\":\"analog_read\",\"pin\":34}", false));
    assert(!execute_command("broken", 6));
    assert(!execute_command("{}trailing", 10));
    assert(!execute_command("[]", 2));
    driver_ok = true;
    timers_available = true;
    cJSON_Delete(run("{\"action\":\"get_device_info\"}", true));
    char *heartbeat = build_heartbeat_payload(42, -55);
    assert(heartbeat);
    cJSON *heartbeat_json = cJSON_Parse(heartbeat);
    assert(heartbeat_json);
    assert(!strcmp(cJSON_GetObjectItem(heartbeat_json, "device_id")->valuestring, "esp32-001"));
    assert(cJSON_GetObjectItem(heartbeat_json, "protocol_version")->valueint == 2);
    assert(cJSON_GetObjectItem(heartbeat_json, "uptime_seconds")->valueint == 42);
    assert(cJSON_GetObjectItem(heartbeat_json, "wifi_rssi")->valueint == -55);
    cJSON_Delete(heartbeat_json);
    cJSON_free(heartbeat);
    cJSON_Delete(run("{\"action\":\"save_program\",\"program\":{\"name\":\"blink\",\"autostart\":true,\"repeat\":0,\"steps\":[{\"action\":\"digital_write\",\"pin\":25,\"state\":\"high\"},{\"action\":\"wait\",\"milliseconds\":100},{\"action\":\"digital_write\",\"pin\":25,\"state\":\"low\"},{\"action\":\"wait\",\"milliseconds\":100}]}}", true));
    cJSON_Delete(run("{\"action\":\"start_program\",\"name\":\"blink\"}", true));
    int previous_i2c_writes = i2c_write_calls;
    cJSON_Delete(run("{\"action\":\"i2c_write\",\"sda_pin\":25,\"scl_pin\":26,\"address\":118,\"register\":32,\"data\":[1]}", false));
    assert(i2c_write_calls == previous_i2c_writes);
    program_tick();
    assert(levels[25] == 1);
    fake_now = 99; program_tick(); assert(levels[25] == 1);
    fake_now = 100; program_tick(); assert(levels[25] == 0);
    fake_now = 200; program_tick(); assert(levels[25] == 1);
    cJSON_Delete(run("{\"action\":\"digital_write\",\"pin\":25,\"state\":\"low\"}", false));
    cJSON_Delete(run("{\"action\":\"delete_program\",\"name\":\"blink\"}", false));
    cJSON_Delete(run("{\"action\":\"stop_program\",\"name\":\"blink\"}", true));
    assert(levels[25] == 0);
    cJSON_free(programs[0].json);
    memset(programs, 0, sizeof(programs));
    restore_programs();
    assert(programs[0].running);
    program_tick(); assert(levels[25] == 1);
    cJSON_Delete(run("{\"action\":\"stop_program\",\"name\":\"blink\"}", true));
    storage_ok = false;
    cJSON_Delete(run("{\"action\":\"delete_program\",\"name\":\"blink\"}", false));
    assert(find_program("blink") == 0);
    storage_ok = true;
    cJSON_Delete(run("{\"action\":\"delete_program\",\"name\":\"blink\"}", true));
    assert(find_program("blink") == -1);
    install_fixture("examples/input-pulse.json");
    Program *pulse = &programs[find_program("input_pulse")];
    digital_input = 1;
    assert(!start_program_runtime(pulse));
    program_tick(); assert(levels[25] == 0); // No edge at startup.
    digital_input = 0; fake_now += 20; program_tick();
    digital_input = 1; fake_now += 20; program_tick();
    assert(levels[25] == 1);
    fake_now += 4980; program_tick(); assert(levels[25] == 1);
    fake_now += 20; program_tick(); assert(levels[25] == 0);
    install_fixture("examples/adc-pwm.json");
    Program *adc_program = &programs[find_program("adc_pwm")];
    assert(start_program_runtime(adc_program)); // Input GPIO 34 is already owned.
    cJSON_Delete(run("{\"action\":\"stop_program\",\"name\":\"input_pulse\"}", true));
    assert(!start_program_runtime(adc_program));
    analog_input = 2048; program_tick(); assert(levels[26] == 128);
    analog_input = 1000; fake_now += 20; program_tick(); assert(levels[26] == 0);
    driver_ok = false; fake_now += 20; program_tick();
    assert(adc_program->fault && adc_program->running);
    driver_ok = true; program_tick();
    assert(!adc_program->running && adc_program->error && levels[26] == 0);
    storage_ok = false;
    cJSON_Delete(run("{\"action\":\"save_program\",\"program\":{\"name\":\"new\",\"steps\":[{\"action\":\"wait\",\"milliseconds\":20}]}}", false));
    assert(find_program("new") == -1);
    storage_ok = true;
    cJSON_Delete(run("{\"action\":\"save_program\",\"program\":{\"name\":\"bad\",\"repeat\":0,\"steps\":[{\"action\":\"digital_write\",\"pin\":25,\"state\":\"high\"}]}}", false));
    cJSON_Delete(run("{\"action\":\"save_program\",\"program\":{\"name\":\"bad\",\"unknown\":true,\"steps\":[{\"action\":\"wait\",\"milliseconds\":20}]}}", false));
    assert(find_program("bad") == -1);
    cJSON_Delete(run("{\"action\":\"get_program_status\",\"name\":\"adc_pwm\"}", true));
    cJSON_Delete(run("{\"action\":\"get_program\",\"name\":\"input_pulse\"}", true));
    cJSON_Delete(run("{\"action\":\"list_programs\"}", true));
    for (int i = 0; i < MAX_PROGRAMS; ++i) {
        cJSON_free(programs[i].json);
        free(stored[i]);
    }
    puts("All C firmware protocol, persistence, rules and sequence tests passed");
    return 0;
}
