#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <limits.h>
#include <math.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "cJSON.h"
#include "form_decode.h"

enum {
    LED_PIN = 2,
    MAX_DURATION_SECONDS = 3600,
    CHANNEL_COUNT = 8,
    MAX_TIMED_OUTPUTS = 8,
    MAX_PAYLOAD = 4096,
    MAX_PROGRAM_JSON = 3072,
    MAX_PROGRAMS = 4,
    MAX_STEPS = 32,
    MAX_RULES = 8,
    MAX_DELAY_MS = 3600000,
    I2C_MAX_TRANSFER = 128,
    I2C_DEFAULT_FREQUENCY_HZ = 100000,
    I2C_MIN_FREQUENCY_HZ = 10000,
    I2C_MAX_FREQUENCY_HZ = 1000000,
    POLL_INTERVAL_MS = 20,
};

static const int OUTPUT_PINS[] = {2, 4, 5, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33};
static const int INPUT_PINS[] = {32, 33, 34, 35, 36, 39};

static bool contains_pin(const int *pins, size_t count, int pin) {
    for (size_t i = 0; i < count; ++i) {
        if (pins[i] == pin) return true;
    }
    return false;
}

static bool is_allowed_output(int pin) {
    return contains_pin(OUTPUT_PINS, sizeof(OUTPUT_PINS) / sizeof(OUTPUT_PINS[0]), pin);
}

static bool is_allowed_input(int pin) {
    return contains_pin(INPUT_PINS, sizeof(INPUT_PINS) / sizeof(INPUT_PINS[0]), pin);
}

static bool can_schedule_output(int pin, int duration_seconds);
static void clear_timed_output(int pin);
static void schedule_output(int pin, int duration_seconds);
static bool set_digital_output(int pin, bool high);
static bool set_pwm_output(int pin, int duty);
static bool read_digital_input(int pin, int *value);
static bool read_analog_input(int pin, int *value);
static int read_led_state(void);
static bool i2c_write_bytes(int sda, int scl, int address, int reg, int frequency,
                            const uint8_t *data, size_t length);
static bool i2c_read_bytes(int sda, int scl, int address, int reg, int frequency,
                           uint8_t *data, size_t length);
static int64_t runtime_milliseconds(void);
static bool store_program(int slot, const char *json);
static char *load_program(int slot);

typedef struct {
    char wifi_ssid[33];
    char wifi_password[65];
    char mqtt_host[128];
    char mqtt_user[64];
    char mqtt_pass[64];
    int mqtt_port;
    bool pending;
} DeviceConfig;

static bool config_string(const cJSON *json, const char *name, char *target, size_t size,
                          bool required) {
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(json, name);
    if (!item) {
        target[0] = '\0';
        return !required;
    }
    if (!cJSON_IsString(item) || strlen(item->valuestring) >= size) return false;
    if (required && !item->valuestring[0]) return false;
    strcpy(target, item->valuestring);
    return true;
}

// Payload of the USB "@config" line.
static bool parse_device_config(const char *text, DeviceConfig *config) {
    cJSON *json = cJSON_Parse(text);
    if (!json) return false;
    const cJSON *port = cJSON_GetObjectItemCaseSensitive(json, "mqtt_port");
    bool ok = config_string(json, "wifi_ssid", config->wifi_ssid, sizeof(config->wifi_ssid), true)
        && config_string(json, "wifi_password", config->wifi_password,
                         sizeof(config->wifi_password), false)
        && config_string(json, "mqtt_host", config->mqtt_host, sizeof(config->mqtt_host), true)
        && config_string(json, "mqtt_user", config->mqtt_user, sizeof(config->mqtt_user), false)
        && config_string(json, "mqtt_pass", config->mqtt_pass, sizeof(config->mqtt_pass), false)
        && cJSON_IsNumber(port) && port->valuedouble >= 1 && port->valuedouble <= 65535
        && port->valuedouble == (int)port->valuedouble;
    config->mqtt_port = ok ? port->valueint : 0;
    config->pending = false;
    cJSON_Delete(json);
    return ok;
}

// Host protocol tests replace only hardware and omit ESP-IDF startup/networking.
#ifndef FIRMWARE_COMMAND_TEST

#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "driver/ledc.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_check.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_netif_sntp.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "esp_http_server.h"
#include "mqtt_client.h"
#include "nvs_flash.h"
#include "nvs.h"

#include "driver/uart.h"
#include "esp_crt_bundle.h"
#include "esp_mac.h"

// Without include/secrets.h (or with -DUNIVERSAL_FIRMWARE) one image serves every board:
// Wi-Fi and MQTT arrive over USB or the portal and TLS uses the public CA bundle.
#if !defined(UNIVERSAL_FIRMWARE) && __has_include("secrets.h")
#include "secrets.h"
#else
#define UNIVERSAL_BUILD 1
static const char WIFI_SSID[] = "";
static const char WIFI_PASSWORD[] = "";
static const char MQTT_HOST[] = "";
static const int MQTT_PORT = 8883;
static const char MQTT_USER[] = "";
static const char MQTT_PASS[] = "";
#endif

static const char TAG[] = "esp32-agent";
static char command_topic[64];
static char response_topic[64];
static char heartbeat_topic[64];
static const EventBits_t WIFI_CONNECTED = BIT0;

typedef struct {
    size_t length;
    bool from_usb;
    char data[MAX_PAYLOAD + 1];
} Message;

static EventGroupHandle_t network_events;
static QueueHandle_t commands;
static QueueHandle_t responses;
static QueueHandle_t usb_responses;
static volatile bool mqtt_connected;
static int pwm_pins[CHANNEL_COUNT] = {-1, -1, -1, -1, -1, -1, -1, -1};
static adc_oneshot_unit_handle_t adc;

typedef struct {
    bool active;
    int pin;
    int64_t stop_at;
} TimedOutput;

static TimedOutput timers[MAX_TIMED_OUTPUTS];

static int pwm_channel(int pin) {
    for (int i = 0; i < CHANNEL_COUNT; ++i) {
        if (pwm_pins[i] == pin) return i;
    }
    return -1;
}

static bool stop_pwm(int pin) {
    int channel = pwm_channel(pin);
    if (channel < 0) return true;
    if (ledc_stop(LEDC_LOW_SPEED_MODE, (ledc_channel_t)channel, 0) != ESP_OK) return false;
    if (gpio_reset_pin((gpio_num_t)pin) != ESP_OK) return false;
    pwm_pins[channel] = -1;
    return true;
}

static bool configure_gpio(int pin, gpio_mode_t mode) {
    gpio_config_t config = {0};
    config.pin_bit_mask = 1ULL << pin;
    config.mode = mode;
    config.pull_up_en = GPIO_PULLUP_DISABLE;
    config.pull_down_en = GPIO_PULLDOWN_DISABLE;
    config.intr_type = GPIO_INTR_DISABLE;
    return gpio_config(&config) == ESP_OK;
}

static bool set_digital_output(int pin, bool high) {
    if (!is_allowed_output(pin) || !stop_pwm(pin)) return false;
    // Enable the input buffer too, so get_led_state reads the actual output.
    if (!configure_gpio(pin, GPIO_MODE_INPUT_OUTPUT)) return false;
    return gpio_set_level((gpio_num_t)pin, high ? 1 : 0) == ESP_OK;
}

static void hardware_init(void) {
    ledc_timer_config_t timer = {0};
    timer.speed_mode = LEDC_LOW_SPEED_MODE;
    timer.duty_resolution = LEDC_TIMER_8_BIT;
    timer.timer_num = LEDC_TIMER_0;
    timer.freq_hz = 5000;
    timer.clk_cfg = LEDC_AUTO_CLK;
    ESP_ERROR_CHECK(ledc_timer_config(&timer));

    adc_oneshot_unit_init_cfg_t adc_config = {0};
    adc_config.unit_id = ADC_UNIT_1;
    ESP_ERROR_CHECK(adc_oneshot_new_unit(&adc_config, &adc));
    ESP_ERROR_CHECK(set_digital_output(LED_PIN, false) ? ESP_OK : ESP_FAIL);
}

#ifndef FIRMWARE_COMMAND_TEST
static bool i2c_write_bytes(int sda, int scl, int address, int reg, int frequency,
                            const uint8_t *data, size_t length) {
    i2c_master_bus_handle_t bus = NULL;
    i2c_master_dev_handle_t device = NULL;
    i2c_master_bus_config_t bus_config = {
        .i2c_port = -1,
        .sda_io_num = (gpio_num_t)sda,
        .scl_io_num = (gpio_num_t)scl,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .trans_queue_depth = 1,
        .flags.enable_internal_pullup = 1,
    };
    i2c_device_config_t device_config = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = (uint16_t)address,
        .scl_speed_hz = (uint32_t)frequency,
    };
    uint8_t buffer[I2C_MAX_TRANSFER + 1];
    buffer[0] = (uint8_t)reg;
    memcpy(buffer + 1, data, length);
    bool success = i2c_new_master_bus(&bus_config, &bus) == ESP_OK
        && i2c_master_bus_add_device(bus, &device_config, &device) == ESP_OK
        && i2c_master_transmit(device, buffer, length + 1, 1000) == ESP_OK;
    if (device) i2c_master_bus_rm_device(device);
    if (bus) i2c_del_master_bus(bus);
    return success;
}

static bool i2c_read_bytes(int sda, int scl, int address, int reg, int frequency,
                           uint8_t *data, size_t length) {
    i2c_master_bus_handle_t bus = NULL;
    i2c_master_dev_handle_t device = NULL;
    i2c_master_bus_config_t bus_config = {
        .i2c_port = -1,
        .sda_io_num = (gpio_num_t)sda,
        .scl_io_num = (gpio_num_t)scl,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .trans_queue_depth = 1,
        .flags.enable_internal_pullup = 1,
    };
    i2c_device_config_t device_config = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = (uint16_t)address,
        .scl_speed_hz = (uint32_t)frequency,
    };
    uint8_t register_address = (uint8_t)reg;
    bool success = i2c_new_master_bus(&bus_config, &bus) == ESP_OK
        && i2c_master_bus_add_device(bus, &device_config, &device) == ESP_OK
        && i2c_master_transmit_receive(device, &register_address, 1, data, length, 1000) == ESP_OK;
    if (device) i2c_master_bus_rm_device(device);
    if (bus) i2c_del_master_bus(bus);
    return success;
}
#endif

static void clear_timed_output(int pin) {
    for (size_t i = 0; i < MAX_TIMED_OUTPUTS; ++i) {
        if (timers[i].active && timers[i].pin == pin) timers[i].active = false;
    }
}

static bool can_schedule_output(int pin, int duration_seconds) {
    if (duration_seconds == 0) return true;
    for (size_t i = 0; i < MAX_TIMED_OUTPUTS; ++i) {
        if (!timers[i].active || timers[i].pin == pin) return true;
    }
    return false;
}

static void schedule_output(int pin, int duration_seconds) {
    clear_timed_output(pin);
    if (duration_seconds == 0) return;
    for (size_t i = 0; i < MAX_TIMED_OUTPUTS; ++i) {
        if (!timers[i].active) {
            timers[i] = (TimedOutput){
                .active = true,
                .pin = pin,
                .stop_at = esp_timer_get_time() + (int64_t)duration_seconds * 1000000,
            };
            return;
        }
    }
}

static void hardware_service_timers(void) {
    int64_t now = esp_timer_get_time();
    for (size_t i = 0; i < MAX_TIMED_OUTPUTS; ++i) {
        if (timers[i].active && now >= timers[i].stop_at) {
            // Retry next cycle if the driver fails; never silently lose a deadline.
            if (set_digital_output(timers[i].pin, false)) timers[i].active = false;
        }
    }
}

static bool set_pwm_output(int pin, int duty) {
    if (!is_allowed_output(pin) || duty < 0 || duty > 255) return false;
    int channel = pwm_channel(pin);
    if (channel < 0) {
        for (int i = 0; i < CHANNEL_COUNT; ++i) {
            if (pwm_pins[i] == -1) { channel = i; break; }
        }
        if (channel < 0) return false;
        ledc_channel_config_t config = {0};
        config.gpio_num = pin;
        config.speed_mode = LEDC_LOW_SPEED_MODE;
        config.channel = (ledc_channel_t)channel;
        config.timer_sel = LEDC_TIMER_0;
        config.duty = duty;
        if (ledc_channel_config(&config) != ESP_OK) return false;
        pwm_pins[channel] = pin;
        gpio_input_enable((gpio_num_t)pin);
    }
    return ledc_set_duty(LEDC_LOW_SPEED_MODE, (ledc_channel_t)channel, duty) == ESP_OK
        && ledc_update_duty(LEDC_LOW_SPEED_MODE, (ledc_channel_t)channel) == ESP_OK;
}

static bool read_digital_input(int pin, int *value) {
    if (!is_allowed_input(pin) || !stop_pwm(pin) || !configure_gpio(pin, GPIO_MODE_INPUT)) return false;
    clear_timed_output(pin);
    *value = gpio_get_level((gpio_num_t)pin);
    return true;
}

static bool read_analog_input(int pin, int *value) {
    if (!is_allowed_input(pin) || !stop_pwm(pin)) return false;
    adc_unit_t unit;
    adc_channel_t channel;
    if (adc_oneshot_io_to_channel(pin, &unit, &channel) != ESP_OK || unit != ADC_UNIT_1) return false;
    adc_oneshot_chan_cfg_t config = {0};
    config.atten = ADC_ATTEN_DB_12;
    config.bitwidth = ADC_BITWIDTH_12;
    if (adc_oneshot_config_channel(adc, channel, &config) != ESP_OK) return false;
    clear_timed_output(pin);
    return adc_oneshot_read(adc, channel, value) == ESP_OK;
}

static int read_led_state(void) { return gpio_get_level((gpio_num_t)LED_PIN); }

static int64_t runtime_milliseconds(void) { return esp_timer_get_time() / 1000; }

static bool store_program(int slot, const char *json) {
    nvs_handle_t handle;
    if (nvs_open("programs", NVS_READWRITE, &handle) != ESP_OK) return false;
    char key[8];
    snprintf(key, sizeof(key), "p%d", slot);
    esp_err_t result = json ? nvs_set_str(handle, key, json) : nvs_erase_key(handle, key);
    if (result == ESP_ERR_NVS_NOT_FOUND && !json) result = ESP_OK;
    if (result == ESP_OK) result = nvs_commit(handle);
    nvs_close(handle);
    return result == ESP_OK;
}

static char *load_program(int slot) {
    nvs_handle_t handle;
    if (nvs_open("programs", NVS_READONLY, &handle) != ESP_OK) return NULL;
    char key[8];
    snprintf(key, sizeof(key), "p%d", slot);
    size_t size = 0;
    char *json = NULL;
    if (nvs_get_str(handle, key, NULL, &size) == ESP_OK && size <= MAX_PROGRAM_JSON + 1) {
        json = malloc(size);
        if (json && nvs_get_str(handle, key, json, &size) != ESP_OK) {
            free(json);
            json = NULL;
        }
    }
    nvs_close(handle);
    return json;
}
#endif

// Replaced at startup by the configured or MAC derived identifier.
static char device_id[33] = "esp32-001";

static const char *string_field(const cJSON *object, const char *name) {
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(object, name);
    return cJSON_IsString(item) ? item->valuestring : "";
}

static bool integer_field(const cJSON *object, const char *name, int *value) {
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(object, name);
    if (!cJSON_IsNumber(item) || !isfinite(item->valuedouble)
        || item->valuedouble < INT_MIN || item->valuedouble > INT_MAX
        || trunc(item->valuedouble) != item->valuedouble) return false;
    *value = (int)item->valuedouble;
    return true;
}

typedef struct {
    int kind; // 0 = digital, 1 = PWM, 2 = wait
    int pin;
    int value;
} ProgramStep;

typedef struct {
    bool analog;
    int pin;
    int comparison; // 0 = equal, 1 = above, 2 = below
    int threshold;
    int output_pin;
    bool pwm;
    int on_value;
    int off_value;
    bool pulse;
    int duration_ms;
    bool initialized;
    bool previous_match;
    int64_t stop_at;
    int last_value;
} ProgramRule;

typedef struct {
    char name[33];
    char *json;
    bool autostart;
    int repeat;
    ProgramStep steps[MAX_STEPS];
    int step_count;
    ProgramRule rules[MAX_RULES];
    int rule_count;
    uint64_t outputs;
    uint64_t inputs;
    bool running;
    bool fault;
    const char *error;
    int next_step;
    int iterations;
    bool sequence_done;
    int64_t wake_at;
    int64_t poll_at;
} Program;

static Program programs[MAX_PROGRAMS];

static bool allowed_fields(const cJSON *object, const char *fields) {
    if (!cJSON_IsObject(object)) return false;
    const cJSON *field;
    cJSON_ArrayForEach(field, object) {
        char token[64];
        if (!field->string || strlen(field->string) > 60) return false;
        snprintf(token, sizeof(token), "|%s|", field->string);
        if (!strstr(fields, token)) return false;
        for (const cJSON *other = field->next; other; other = other->next) {
            if (other->string && !strcmp(field->string, other->string)) return false;
        }
    }
    return true;
}

static bool optional_bool(const cJSON *object, const char *name, bool *value) {
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(object, name);
    *value = cJSON_IsTrue(item);
    return !item || cJSON_IsBool(item);
}

static bool ranged_integer(const cJSON *object, const char *name, int *value, int min, int max) {
    return integer_field(object, name, value) && *value >= min && *value <= max;
}

static bool valid_program_name(const char *name) {
    size_t length = strlen(name);
    if (!length || length > 32) return false;
    for (size_t i = 0; i < length; ++i) {
        char c = name[i];
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
              || (c >= '0' && c <= '9') || c == '_' || c == '-')) return false;
    }
    return true;
}

static const char *parse_step(const cJSON *item, ProgramStep *step) {
    const char *action = string_field(item, "action");
    if (!strcmp(action, "wait")) {
        step->kind = 2;
        if (!allowed_fields(item, "|action|milliseconds|")
            || !ranged_integer(item, "milliseconds", &step->value, POLL_INTERVAL_MS, MAX_DELAY_MS))
            return "Wait wymaga milliseconds od 20 do 3600000";
        return NULL;
    }
    step->kind = !strcmp(action, "pwm_write") ? 1 : 0;
    if (strcmp(action, "digital_write") && strcmp(action, "pwm_write")) return "Nieznana akcja kroku";
    if (!integer_field(item, "pin", &step->pin) || !is_allowed_output(step->pin))
        return "Niedozwolony pin kroku";
    if (step->kind == 1) {
        if (!allowed_fields(item, "|action|pin|duty|")
            || !ranged_integer(item, "duty", &step->value, 0, 255)) return "Niepoprawny krok PWM";
    } else {
        const char *state = string_field(item, "state");
        if (!allowed_fields(item, "|action|pin|state|") || (strcmp(state, "high") && strcmp(state, "low")))
            return "Niepoprawny krok cyfrowy";
        step->value = !strcmp(state, "high");
    }
    return NULL;
}

static const char *parse_rule(const cJSON *item, ProgramRule *rule) {
    if (!allowed_fields(item, "|input|pin|operator|value|output_pin|output|on_value|off_value|mode|duration_ms|"))
        return "Nieznane pole reguly";
    const char *input = string_field(item, "input");
    const char *output = string_field(item, "output");
    const char *op = string_field(item, "operator");
    const char *mode = string_field(item, "mode");
    rule->analog = !strcmp(input, "analog");
    rule->pwm = !strcmp(output, "pwm");
    if ((strcmp(input, "digital") && strcmp(input, "analog"))
        || (strcmp(output, "digital") && strcmp(output, "pwm"))) return "Niepoprawny typ I/O";
    if (!integer_field(item, "pin", &rule->pin) || !is_allowed_input(rule->pin)
        || !integer_field(item, "output_pin", &rule->output_pin) || !is_allowed_output(rule->output_pin))
        return "Niedozwolony pin reguly";
    rule->comparison = !strcmp(op, "gt") ? 1 : !strcmp(op, "lt") ? 2 : 0;
    if ((strcmp(op, "eq") && strcmp(op, "gt") && strcmp(op, "lt"))
        || !ranged_integer(item, "value", &rule->threshold, 0, rule->analog ? 4095 : 1))
        return "Niepoprawny warunek reguly";
    if (!ranged_integer(item, "on_value", &rule->on_value, 0, rule->pwm ? 255 : 1)
        || !ranged_integer(item, "off_value", &rule->off_value, 0, rule->pwm ? 255 : 1))
        return "Niepoprawna wartosc wyjscia reguly";
    rule->pulse = !strcmp(mode, "rising");
    if (strcmp(mode, "level") && strcmp(mode, "rising")) return "Tryb reguly: level lub rising";
    if (rule->pulse) {
        if (!ranged_integer(item, "duration_ms", &rule->duration_ms, POLL_INTERVAL_MS, MAX_DELAY_MS))
            return "Impuls wymaga duration_ms od 20 do 3600000";
    } else if (cJSON_GetObjectItemCaseSensitive(item, "duration_ms")) return "duration_ms tylko dla rising";
    return NULL;
}

static const char *parse_program(const cJSON *object, Program *program) {
    memset(program, 0, sizeof(*program));
    if (!allowed_fields(object, "|name|autostart|repeat|steps|rules|")) return "Nieznane pole programu";
    const char *name = string_field(object, "name");
    if (!valid_program_name(name)) return "Nazwa: 1-32 znaki A-Z a-z 0-9 _ -";
    strcpy(program->name, name);
    if (!optional_bool(object, "autostart", &program->autostart)) return "autostart musi byc boolean";
    program->repeat = 1;
    if (cJSON_GetObjectItemCaseSensitive(object, "repeat")
        && !ranged_integer(object, "repeat", &program->repeat, 0, 1000000)) return "Niepoprawne repeat";
    const cJSON *steps = cJSON_GetObjectItemCaseSensitive(object, "steps");
    const cJSON *rules = cJSON_GetObjectItemCaseSensitive(object, "rules");
    if ((steps && !cJSON_IsArray(steps)) || (rules && !cJSON_IsArray(rules))) return "steps/rules musza byc tablicami";
    program->step_count = cJSON_GetArraySize(steps);
    program->rule_count = cJSON_GetArraySize(rules);
    if (program->step_count > MAX_STEPS || program->rule_count > MAX_RULES
        || (!program->step_count && !program->rule_count)) return "Program: 1-32 kroki lub 1-8 regul";
    bool has_wait = false;
    for (int i = 0; i < program->step_count; ++i) {
        ProgramStep *step = &program->steps[i];
        const char *error = parse_step(cJSON_GetArrayItem(steps, i), step);
        if (error) return error;
        if (step->kind == 2) has_wait = true;
        else program->outputs |= 1ULL << step->pin;
    }
    if (!program->repeat && program->step_count && !has_wait) return "Petla repeat=0 wymaga wait";
    for (int i = 0; i < program->rule_count; ++i) {
        ProgramRule *rule = &program->rules[i];
        const char *error = parse_rule(cJSON_GetArrayItem(rules, i), rule);
        if (error) return error;
        for (int previous = 0; previous < i; ++previous) {
            if (program->rules[previous].pin == rule->pin && program->rules[previous].analog != rule->analog)
                return "Ten sam pin nie moze miec dwoch trybow wejscia";
        }
        uint64_t output = 1ULL << rule->output_pin;
        if (program->outputs & output) return "Reguly i sekwencja musza miec rozne wyjscia";
        program->outputs |= output;
        program->inputs |= 1ULL << rule->pin;
    }
    if (program->inputs & program->outputs) return "Pin nie moze byc wejsciem i wyjsciem programu";
    return NULL;
}

static int find_program(const char *name) {
    for (int i = 0; i < MAX_PROGRAMS; ++i) {
        if (programs[i].json && !strcmp(programs[i].name, name)) return i;
    }
    return -1;
}

static bool pin_owned(int pin) {
    for (int i = 0; i < MAX_PROGRAMS; ++i) {
        if (programs[i].running && ((programs[i].inputs | programs[i].outputs) & (1ULL << pin))) return true;
    }
    return false;
}

static bool reset_program_outputs(Program *program) {
    bool ok = true;
    for (size_t i = 0; i < sizeof(OUTPUT_PINS) / sizeof(OUTPUT_PINS[0]); ++i) {
        int pin = OUTPUT_PINS[i];
        if (program->outputs & (1ULL << pin)) {
            clear_timed_output(pin);
            if (!set_digital_output(pin, false)) ok = false;
        }
    }
    return ok;
}

static void fail_program(Program *program, const char *error) {
    program->error = error;
    program->fault = true;
    if (reset_program_outputs(program)) program->running = false;
}

static const char *start_program_runtime(Program *program) {
    if (program->running) return program->fault ? "Trwa wylaczanie wyjsc po bledzie" : NULL;
    for (int i = 0; i < MAX_PROGRAMS; ++i) {
        Program *other = &programs[i];
        if (other != program && other->running
            && ((program->inputs | program->outputs) & (other->inputs | other->outputs)))
            return "Piny zajete przez inny program";
    }
    program->running = true;
    program->fault = false;
    program->error = NULL;
    program->next_step = 0;
    program->iterations = 0;
    program->sequence_done = program->step_count == 0;
    program->wake_at = runtime_milliseconds();
    program->poll_at = program->wake_at;
    for (int i = 0; i < program->rule_count; ++i) {
        program->rules[i].initialized = false;
        program->rules[i].stop_at = 0;
    }
    if (!reset_program_outputs(program)) {
        fail_program(program, "Blad inicjalizacji wyjsc");
        return program->error;
    }
    return NULL;
}

static bool write_rule_output(const ProgramRule *rule, int value) {
    return rule->pwm ? set_pwm_output(rule->output_pin, value)
                     : set_digital_output(rule->output_pin, value != 0);
}

static void program_tick(void) {
    int64_t now = runtime_milliseconds();
    for (int i = 0; i < MAX_PROGRAMS; ++i) {
        Program *program = &programs[i];
        if (!program->running) continue;
        if (program->fault) {
            if (reset_program_outputs(program)) program->running = false;
            continue;
        }
        if (now >= program->poll_at) {
            program->poll_at = now + POLL_INTERVAL_MS;
            for (int r = 0; r < program->rule_count; ++r) {
                ProgramRule *rule = &program->rules[r];
                int value;
                bool ok = rule->analog ? read_analog_input(rule->pin, &value) : read_digital_input(rule->pin, &value);
                if (!ok) { fail_program(program, "Blad odczytu wejscia reguly"); break; }
                bool match = rule->comparison == 1 ? value > rule->threshold
                           : rule->comparison == 2 ? value < rule->threshold : value == rule->threshold;
                if (!rule->pulse) {
                    if (!rule->initialized || match != rule->previous_match)
                        ok = write_rule_output(rule, match ? rule->on_value : rule->off_value);
                } else {
                    if (!rule->initialized) ok = write_rule_output(rule, rule->off_value);
                    if (rule->stop_at && now >= rule->stop_at) {
                        ok = write_rule_output(rule, rule->off_value);
                        rule->stop_at = 0;
                    }
                    if (ok && rule->initialized && match && !rule->previous_match) {
                        ok = write_rule_output(rule, rule->on_value);
                        rule->stop_at = now + rule->duration_ms;
                    }
                }
                rule->previous_match = match;
                rule->last_value = value;
                rule->initialized = true;
                if (!ok) { fail_program(program, "Blad wyjscia reguly"); break; }
            }
        }
        if (!program->running || program->fault || program->sequence_done || now < program->wake_at) continue;
        // At most one pass per tick; waits never block other programs or rules.
        for (int budget = 0; budget < MAX_STEPS && !program->sequence_done; ++budget) {
            if (program->next_step == program->step_count) {
                if (program->iterations < INT_MAX) ++program->iterations;
                if (program->repeat && program->iterations >= program->repeat) {
                    program->sequence_done = true;
                    break;
                }
                program->next_step = 0;
            }
            ProgramStep *step = &program->steps[program->next_step++];
            if (step->kind == 2) { program->wake_at = now + step->value; break; }
            bool ok = step->kind == 1 ? set_pwm_output(step->pin, step->value)
                                      : set_digital_output(step->pin, step->value != 0);
            if (!ok) { fail_program(program, "Blad wyjscia sekwencji"); break; }
        }
    }
}

static const char *save_program_definition(const cJSON *object) {
    Program candidate;
    const char *error = parse_program(object, &candidate);
    if (error) return error;
    int slot = find_program(candidate.name);
    if (slot >= 0 && programs[slot].running) return "Zatrzymaj program przed zmiana";
    if (slot < 0) {
        for (int i = 0; i < MAX_PROGRAMS; ++i) {
            if (!programs[i].json) { slot = i; break; }
        }
    }
    if (slot < 0) return "Brak miejsca: maksymalnie 4 programy";
    candidate.json = cJSON_PrintUnformatted(object);
    if (!candidate.json) return "Brak pamieci";
    if (strlen(candidate.json) > MAX_PROGRAM_JSON) error = "Program przekracza 3072 bajty";
    else if (!store_program(slot, candidate.json)) error = "Blad zapisu programu w NVS";
    if (error) { cJSON_free(candidate.json); return error; }
    cJSON_free(programs[slot].json);
    programs[slot] = candidate;
    return NULL;
}

static void restore_programs(void) {
    for (int i = 0; i < MAX_PROGRAMS; ++i) {
        char *json = load_program(i);
        if (!json) continue;
        cJSON *object = cJSON_Parse(json);
        Program candidate;
        const char *error = parse_program(object, &candidate);
        if (!error && find_program(candidate.name) < 0) {
            candidate.json = json;
            programs[i] = candidate;
        } else free(json);
        cJSON_Delete(object);
    }
    for (int i = 0; i < MAX_PROGRAMS; ++i) {
        if (programs[i].json && programs[i].autostart) {
            const char *error = start_program_runtime(&programs[i]);
            if (error) programs[i].error = error;
        }
    }
}

static cJSON *program_status(const Program *program) {
    cJSON *status = cJSON_CreateObject();
    if (!status) return NULL;
    cJSON_AddStringToObject(status, "name", program->name);
    cJSON_AddBoolToObject(status, "running", program->running);
    cJSON_AddBoolToObject(status, "autostart", program->autostart);
    cJSON_AddBoolToObject(status, "sequence_done", program->sequence_done);
    cJSON_AddNumberToObject(status, "next_step", program->next_step);
    cJSON_AddNumberToObject(status, "iterations", program->iterations);
    if (program->error) cJSON_AddStringToObject(status, "error", program->error);
    cJSON *inputs = cJSON_AddArrayToObject(status, "inputs");
    for (int i = 0; i < program->rule_count; ++i) {
        const ProgramRule *rule = &program->rules[i];
        cJSON *input = cJSON_CreateObject();
        cJSON_AddNumberToObject(input, "pin", rule->pin);
        cJSON_AddStringToObject(input, "type", rule->analog ? "analog" : "digital");
        cJSON_AddBoolToObject(input, "sampled", rule->initialized);
        if (rule->initialized) cJSON_AddNumberToObject(input, "value", rule->last_value);
        cJSON_AddItemToArray(inputs, input);
    }
    return status;
}

static bool handle_program_command(const cJSON *command, cJSON *response, const char **error) {
    const char *action = string_field(command, "action");
    if (!strcmp(action, "get_device_info")) {
        cJSON_AddStringToObject(response, "device_id", device_id);
        cJSON_AddNumberToObject(response, "protocol_version", 2);
        cJSON_AddStringToObject(response, "runtime", "native-c-rules");
        cJSON_AddItemToObject(response, "output_pins", cJSON_CreateIntArray(OUTPUT_PINS, sizeof(OUTPUT_PINS) / sizeof(OUTPUT_PINS[0])));
        cJSON_AddItemToObject(response, "input_pins", cJSON_CreateIntArray(INPUT_PINS, sizeof(INPUT_PINS) / sizeof(INPUT_PINS[0])));
        cJSON_AddNumberToObject(response, "max_programs", MAX_PROGRAMS);
        cJSON_AddNumberToObject(response, "max_steps", MAX_STEPS);
        cJSON_AddNumberToObject(response, "max_rules", MAX_RULES);
        cJSON_AddNumberToObject(response, "max_program_bytes", MAX_PROGRAM_JSON);
        cJSON_AddNumberToObject(response, "poll_interval_ms", POLL_INTERVAL_MS);
        cJSON_AddStringToObject(response, "rule_modes", "level,rising");
    } else if (!strcmp(action, "save_program")) {
        *error = save_program_definition(cJSON_GetObjectItemCaseSensitive(command, "program"));
    } else if (!strcmp(action, "list_programs")) {
        cJSON *list = cJSON_AddArrayToObject(response, "programs");
        for (int i = 0; i < MAX_PROGRAMS; ++i) {
            if (programs[i].json) cJSON_AddItemToArray(list, program_status(&programs[i]));
        }
    } else if (!strcmp(action, "get_program") || !strcmp(action, "get_program_status")
               || !strcmp(action, "start_program") || !strcmp(action, "stop_program")
               || !strcmp(action, "delete_program")) {
        int slot = find_program(string_field(command, "name"));
        if (slot < 0) { *error = "Nie znaleziono programu"; return true; }
        Program *program = &programs[slot];
        if (!strcmp(action, "start_program")) *error = start_program_runtime(program);
        else if (!strcmp(action, "stop_program")) {
            if (program->running) {
                if (!reset_program_outputs(program)) {
                    fail_program(program, "Blad zatrzymywania wyjsc");
                    *error = program->error;
                } else program->running = false;
            }
        } else if (!strcmp(action, "delete_program")) {
            if (program->running) *error = "Zatrzymaj program przed usunieciem";
            else if (!store_program(slot, NULL)) *error = "Blad usuwania z NVS";
            else {
                cJSON_free(program->json);
                memset(program, 0, sizeof(*program));
                return true;
            }
        } else if (!strcmp(action, "get_program")) {
            cJSON_AddItemToObject(response, "program", cJSON_Parse(program->json));
        }
        cJSON_AddItemToObject(response, "status", program_status(program));
    } else return false;
    return true;
}

static bool is_allowed_i2c_pin(int pin) {
    // GPIO 6-11 are connected to the ESP32 flash and GPIO 34-39 are input-only.
    return pin >= 0 && pin <= 33 && !(pin >= 6 && pin <= 11);
}

static bool i2c_config_fields(const cJSON *command, int *sda, int *scl,
                              int *address, int *reg, int *frequency) {
    *frequency = I2C_DEFAULT_FREQUENCY_HZ;
    if (!integer_field(command, "sda_pin", sda)
        || !integer_field(command, "scl_pin", scl)
        || !integer_field(command, "address", address)
        || !integer_field(command, "register", reg)) return false;
    const cJSON *frequency_item = cJSON_GetObjectItemCaseSensitive(command, "frequency_hz");
    if (frequency_item && !integer_field(command, "frequency_hz", frequency)) return false;
    return is_allowed_i2c_pin(*sda) && is_allowed_i2c_pin(*scl) && *sda != *scl
        && *address >= 0x08 && *address <= 0x77
        && *reg >= 0 && *reg <= 0xff
        && *frequency >= I2C_MIN_FREQUENCY_HZ && *frequency <= I2C_MAX_FREQUENCY_HZ;
}

static bool i2c_data_array(const cJSON *command, uint8_t *data, size_t *length) {
    const cJSON *items = cJSON_GetObjectItemCaseSensitive(command, "data");
    if (!cJSON_IsArray(items) || cJSON_GetArraySize(items) > I2C_MAX_TRANSFER) return false;
    *length = (size_t)cJSON_GetArraySize(items);
    for (size_t i = 0; i < *length; ++i) {
        const cJSON *item = cJSON_GetArrayItem(items, (int)i);
        if (!cJSON_IsNumber(item) || !isfinite(item->valuedouble)
            || item->valuedouble < 0 || item->valuedouble > 255
            || trunc(item->valuedouble) != item->valuedouble) return false;
        data[i] = (uint8_t)item->valueint;
    }
    return true;
}

// I2C is configured per transaction so the user may choose SDA/SCL pins.
static bool i2c_command(const cJSON *command, cJSON *response, const char **error) {
    const char *action = string_field(command, "action");
    if (strcmp(action, "i2c_write") && strcmp(action, "i2c_read")) return false;
    int sda = -1, scl = -1, address = -1, reg = -1, frequency = 0;
    if (!i2c_config_fields(command, &sda, &scl, &address, &reg, &frequency)) {
        *error = "Niepoprawna konfiguracja I2C";
        return true;
    }
    if (pin_owned(sda) || pin_owned(scl)) {
        *error = "Pin I2C zajety przez program; najpierw go zatrzymaj";
        return true;
    }
    if (!strcmp(action, "i2c_write")) {
        uint8_t data[I2C_MAX_TRANSFER];
        size_t length = 0;
        if (!i2c_data_array(command, data, &length)) {
            *error = "Data I2C musi byc tablica bajtow (0-255), maksymalnie 128";
            return true;
        }
        if (!i2c_write_bytes(sda, scl, address, reg, frequency, data, length)) {
            *error = "Blad zapisu I2C";
        } else {
            cJSON_AddNumberToObject(response, "bytes", (double)length);
        }
        return true;
    }
    if (!strcmp(action, "i2c_read")) {
        int length = 0;
        if (!integer_field(command, "length", &length) || length < 1 || length > I2C_MAX_TRANSFER) {
            *error = "length I2C musi byc od 1 do 128";
            return true;
        }
        uint8_t data[I2C_MAX_TRANSFER];
        if (!i2c_read_bytes(sda, scl, address, reg, frequency, data, (size_t)length)) {
            *error = "Blad odczytu I2C";
        } else {
            cJSON *items = cJSON_AddArrayToObject(response, "data");
            for (int i = 0; i < length; ++i) cJSON_AddItemToArray(items, cJSON_CreateNumber(data[i]));
        }
        return true;
    }
    return false;
}

static bool duration_field(const cJSON *object, int *duration) {
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(object, "duration_seconds");
    *duration = 0;
    return !item || cJSON_IsNull(item)
        || (integer_field(object, "duration_seconds", duration)
            && *duration >= 0 && *duration <= MAX_DURATION_SECONDS);
}

// Caller owns the returned cJSON allocation and releases it with cJSON_free().
// Invalid JSON is ignored, matching the original firmware.
static char *execute_command(const char *payload, size_t length) {
    const char *end = NULL;
    cJSON *command = cJSON_ParseWithLengthOpts(payload, length, &end, false);
    if (!command) return NULL;
    while (end < payload + length && (*end == ' ' || *end == '\n' || *end == '\r' || *end == '\t')) ++end;
    if (!cJSON_IsObject(command) || end != payload + length) {
        cJSON_Delete(command);
        return NULL;
    }

    const char *action = string_field(command, "action");
    const char *error = NULL;
    const char *state = NULL;
    int pin = -1, value = 0, duration = 0;
    bool has_value = false;
    cJSON *response = cJSON_CreateObject();
    if (!response) { cJSON_Delete(command); return NULL; }

    if (handle_program_command(command, response, &error)) {
        // Runtime commands populate their own response fields.
    } else if (i2c_command(command, response, &error)) {
        // I2C commands populate their own response fields.
    } else if (!strcmp(action, "led_on") || !strcmp(action, "led_off")) {
        pin = LED_PIN;
        bool high = !strcmp(action, "led_on");
        if (pin_owned(pin)) error = "Pin zajety przez program; najpierw go zatrzymaj";
        else if (!set_digital_output(pin, high)) error = "Blad sterownika GPIO";
        else {
            clear_timed_output(pin);
            state = high ? "high" : "low";
        }
    } else if (!strcmp(action, "get_led_state")) {
        pin = LED_PIN;
        value = read_led_state();
        has_value = true;
    } else if (!strcmp(action, "digital_write") || !strcmp(action, "pwm_write")) {
        bool pwm = !strcmp(action, "pwm_write");
        const char *requested = string_field(command, "state");
        if (!integer_field(command, "pin", &pin) || !is_allowed_output(pin))
            error = pwm ? "Niedozwolony pin PWM" : "Niedozwolony pin wyjsciowy";
        else if (pin_owned(pin)) error = "Pin zajety przez program; najpierw go zatrzymaj";
        else if (pwm && (!integer_field(command, "duty", &value) || value < 0 || value > 255))
            error = "PWM musi byc od 0 do 255";
        else if (!duration_field(command, &duration)) error = "Czas musi byc od 0 do 3600 sekund";
        else if (!can_schedule_output(pin, duration)) error = "Brak wolnego timera dla wyjscia";
        else if (!pwm && strcmp(requested, "high") && strcmp(requested, "low"))
            error = "Stan musi byc high albo low";
        else if (pwm ? !set_pwm_output(pin, value) : !set_digital_output(pin, !strcmp(requested, "high")))
            error = pwm ? "Brak wolnego kanalu PWM lub blad sterownika" : "Blad sterownika GPIO";
        else {
            schedule_output(pin, duration);
            if (pwm) has_value = true;
            else state = requested;
        }
    } else if (!strcmp(action, "digital_read") || !strcmp(action, "analog_read")) {
        bool analog = !strcmp(action, "analog_read");
        if (!integer_field(command, "pin", &pin) || !is_allowed_input(pin))
            error = analog ? "Niedozwolony pin analogowy" : "Niedozwolony pin wejsciowy";
        else if (pin_owned(pin)) error = "Pin zajety przez program; odczyt przez status programu";
        else if (analog ? !read_analog_input(pin, &value) : !read_digital_input(pin, &value))
            error = analog ? "Blad odczytu ADC" : "Blad odczytu GPIO";
        else has_value = true;
    } else error = "Nieznana akcja";

    cJSON_AddStringToObject(response, "command_id", string_field(command, "command_id"));
    cJSON_AddStringToObject(response, "action", action);
    cJSON_AddBoolToObject(response, "success", error == NULL);
    if (pin >= 0) cJSON_AddNumberToObject(response, "pin", pin);
    if (state) cJSON_AddStringToObject(response, "state", state);
    if (has_value) cJSON_AddNumberToObject(response, "value", value);
    if (duration > 0 && !error) cJSON_AddNumberToObject(response, "duration_seconds", duration);
    if (error) cJSON_AddStringToObject(response, "error", error);
    if (!strcmp(action, "led_on") || !strcmp(action, "led_off") || !strcmp(action, "get_led_state"))
        cJSON_AddStringToObject(response, "led", read_led_state() ? "on" : "off");
    char *output = cJSON_PrintUnformatted(response);
    cJSON_Delete(response);
    cJSON_Delete(command);
    return output;
}

static char *build_heartbeat_payload(int uptime_seconds, int wifi_rssi) {
    cJSON *heartbeat = cJSON_CreateObject();
    if (!heartbeat) return NULL;
    cJSON_AddStringToObject(heartbeat, "device_id", device_id);
    cJSON_AddNumberToObject(heartbeat, "protocol_version", 2);
    cJSON_AddNumberToObject(heartbeat, "uptime_seconds", uptime_seconds);
    cJSON_AddNumberToObject(heartbeat, "wifi_rssi", wifi_rssi);
    char *payload = cJSON_PrintUnformatted(heartbeat);
    cJSON_Delete(heartbeat);
    return payload;
}

#ifndef FIRMWARE_COMMAND_TEST
// Only this task accesses hardware, including deadlines. TLS/MQTT cannot block it.
static void hardware_task(void *argument) {
    (void)argument;
    hardware_init();
    restore_programs();
    Message message;
    while (true) {
        hardware_service_timers();
        program_tick();
        if (xQueueReceive(commands, &message, pdMS_TO_TICKS(10)) != pdTRUE) continue;
        char *response = execute_command(message.data, message.length);
        if (message.from_usb) {
            // The USB task waits for exactly one answer and prints it itself,
            // so the slow serial line never delays hardware deadlines.
            xQueueSend(usb_responses, &response, portMAX_DELAY);
            continue;
        }
        if (!response) {
            ESP_LOGW(TAG, "Niepoprawny JSON lub brak pamieci");
            continue;
        }
        if (strlen(response) <= MAX_PAYLOAD) {
            if (xQueueSend(responses, &response, 0) != pdTRUE) {
                ESP_LOGW(TAG, "Kolejka odpowiedzi pelna");
                cJSON_free(response);
            }
        } else {
            ESP_LOGW(TAG, "Odpowiedz zbyt duza");
            cJSON_free(response);
        }
    }
}

static void publisher_task(void *argument) {
    esp_mqtt_client_handle_t client = argument;
    char *message;
    while (true) {
        if (xQueueReceive(responses, &message, portMAX_DELAY) == pdTRUE) {
            // Enqueue does not perform network I/O in the hardware task.
            int id = esp_mqtt_client_enqueue(client, response_topic, message, 0, 1, 0, true);
            if (id < 0) ESP_LOGW(TAG, "Nie mozna zakolejkowac odpowiedzi MQTT");
            else ESP_LOGI(TAG, "%s", message);
            cJSON_free(message);
        }
    }
}

static void heartbeat_task(void *argument) {
    esp_mqtt_client_handle_t client = argument;
    TickType_t delay = pdMS_TO_TICKS(1000);
    while (true) {
        vTaskDelay(delay);
        delay = pdMS_TO_TICKS(30000);
        if (!mqtt_connected) continue;
        wifi_ap_record_t ap = {0};
        int rssi = 0;
        if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) rssi = ap.rssi;
        int uptime = (int)(esp_timer_get_time() / 1000000LL);
        char *payload = build_heartbeat_payload(uptime, rssi);
        if (!payload) continue;
        int id = esp_mqtt_client_enqueue(client, heartbeat_topic, payload, 0, 1, 0, false);
        if (id < 0) ESP_LOGW(TAG, "Nie mozna zakolejkowac heartbeat MQTT");
        cJSON_free(payload);
    }
}

static void wifi_event(void *argument, esp_event_base_t base, int32_t id, void *data) {
    (void)argument;
    (void)data;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        ESP_ERROR_CHECK(esp_wifi_connect());
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(network_events, WIFI_CONNECTED);
        ESP_LOGW(TAG, "Utracono Wi-Fi, ponawiam polaczenie");
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        xEventGroupSetBits(network_events, WIFI_CONNECTED);
        ESP_LOGI(TAG, "Wi-Fi polaczone");
    }
}

static void mqtt_event(void *argument, esp_event_base_t base, int32_t id, void *data) {
    (void)argument;
    (void)base;
    esp_mqtt_event_handle_t event = data;
    static Message incoming;
    static size_t received = 0;
    static bool accepting = false;
    if (id == MQTT_EVENT_CONNECTED) {
        mqtt_connected = true;
        ESP_LOGI(TAG, "MQTT polaczone");
        if (esp_mqtt_client_subscribe(event->client, command_topic, 0) < 0)
            ESP_LOGE(TAG, "Nie mozna wyslac subskrypcji");
    } else if (id == MQTT_EVENT_DISCONNECTED) {
        mqtt_connected = false;
        accepting = false;
        ESP_LOGW(TAG, "MQTT rozlaczone, automatyczne ponowienie za 5 s");
    } else if (id == MQTT_EVENT_ERROR) {
        mqtt_connected = false;
        ESP_LOGE(TAG, "Blad MQTT/TLS");
    } else if (id == MQTT_EVENT_DATA) {
        if (event->current_data_offset == 0) {
            received = 0;
            accepting = event->topic_len == (int)strlen(command_topic)
                && event->topic && !memcmp(event->topic, command_topic, event->topic_len)
                && event->total_data_len > 0 && event->total_data_len <= MAX_PAYLOAD;
            if (accepting) incoming.length = (size_t)event->total_data_len;
            incoming.from_usb = false;
        }
        if (!accepting) return;
        if (event->current_data_offset != (int)received
            || event->data_len < 0 || received + (size_t)event->data_len > incoming.length) {
            accepting = false;
            return;
        }
        memcpy(incoming.data + received, event->data, event->data_len);
        received += (size_t)event->data_len;
        if (received == incoming.length) {
            incoming.data[received] = '\0';
            if (xQueueSend(commands, &incoming, 0) != pdTRUE)
                ESP_LOGW(TAG, "Kolejka polecen pelna");
            accepting = false;
        }
    }
}

static DeviceConfig device_config;

static void copy_config_value(char *target, size_t target_size, const char *value) {
    if (!value) return;
    snprintf(target, target_size, "%s", value);
}

static void load_device_config(void) {
    snprintf(device_config.wifi_ssid, sizeof(device_config.wifi_ssid), "%s", WIFI_SSID);
    snprintf(device_config.wifi_password, sizeof(device_config.wifi_password), "%s", WIFI_PASSWORD);
    snprintf(device_config.mqtt_host, sizeof(device_config.mqtt_host), "%s", MQTT_HOST);
    snprintf(device_config.mqtt_user, sizeof(device_config.mqtt_user), "%s", MQTT_USER);
    snprintf(device_config.mqtt_pass, sizeof(device_config.mqtt_pass), "%s", MQTT_PASS);
    device_config.mqtt_port = MQTT_PORT;

    nvs_handle_t handle;
    if (nvs_open("config", NVS_READONLY, &handle) != ESP_OK) return;
    char value[128];
    size_t length;
    const struct { const char *key; char *target; size_t target_size; } fields[] = {
        {"wifi_ssid", device_config.wifi_ssid, sizeof(device_config.wifi_ssid)},
        {"wifi_pass", device_config.wifi_password, sizeof(device_config.wifi_password)},
        {"mqtt_host", device_config.mqtt_host, sizeof(device_config.mqtt_host)},
        {"mqtt_user", device_config.mqtt_user, sizeof(device_config.mqtt_user)},
        {"mqtt_pass", device_config.mqtt_pass, sizeof(device_config.mqtt_pass)},
    };
    for (size_t i = 0; i < sizeof(fields) / sizeof(fields[0]); ++i) {
        length = sizeof(value);
        if (nvs_get_str(handle, fields[i].key, value, &length) == ESP_OK)
            copy_config_value(fields[i].target, fields[i].target_size, value);
    }
    int32_t port;
    if (nvs_get_i32(handle, "mqtt_port", &port) == ESP_OK && port > 0 && port <= 65535)
        device_config.mqtt_port = (int)port;
    uint8_t pending = 0;
    if (nvs_get_u8(handle, "pending", &pending) == ESP_OK) device_config.pending = pending != 0;
    nvs_close(handle);
}

static esp_err_t save_pending_config(const char *ssid, const char *wifi_pass, const char *host,
                                     int port, const char *user, const char *pass) {
    nvs_handle_t handle;
    esp_err_t result = nvs_open("config", NVS_READWRITE, &handle);
    if (result != ESP_OK) return result;
    const char *keys[] = {"wifi_ssid", "wifi_pass", "mqtt_host", "mqtt_user", "mqtt_pass"};
    const char *values[] = {device_config.wifi_ssid, device_config.wifi_password,
                            device_config.mqtt_host, device_config.mqtt_user, device_config.mqtt_pass};
    for (size_t i = 0; i < 5 && result == ESP_OK; ++i) {
        char backup[16]; snprintf(backup, sizeof(backup), "old_%s", keys[i]);
        result = nvs_set_str(handle, backup, values[i]);
    }
    if (result == ESP_OK) result = nvs_set_i32(handle, "old_port", device_config.mqtt_port);
    if (result == ESP_OK) result = nvs_set_str(handle, "wifi_ssid", ssid);
    if (result == ESP_OK) result = nvs_set_str(handle, "wifi_pass", wifi_pass);
    if (result == ESP_OK) result = nvs_set_str(handle, "mqtt_host", host);
    if (result == ESP_OK) result = nvs_set_i32(handle, "mqtt_port", port);
    if (result == ESP_OK) result = nvs_set_str(handle, "mqtt_user", user);
    if (result == ESP_OK) result = nvs_set_str(handle, "mqtt_pass", pass);
    if (result == ESP_OK) result = nvs_set_u8(handle, "pending", 1);
    if (result == ESP_OK) result = nvs_commit(handle);
    nvs_close(handle);
    return result;
}

static void rollback_pending_config(void) {
    nvs_handle_t handle;
    if (nvs_open("config", NVS_READWRITE, &handle) != ESP_OK) return;
    char value[128]; size_t length;
    const char *keys[] = {"wifi_ssid", "wifi_pass", "mqtt_host", "mqtt_user", "mqtt_pass"};
    for (size_t i = 0; i < 5; ++i) {
        char backup[16]; snprintf(backup, sizeof(backup), "old_%s", keys[i]);
        length = sizeof(value);
        if (nvs_get_str(handle, backup, value, &length) == ESP_OK) nvs_set_str(handle, keys[i], value);
    }
    int32_t old_port;
    if (nvs_get_i32(handle, "old_port", &old_port) == ESP_OK) nvs_set_i32(handle, "mqtt_port", old_port);
    nvs_erase_key(handle, "pending"); nvs_commit(handle); nvs_close(handle);
}

static void confirm_pending_config(void) {
    nvs_handle_t handle;
    if (nvs_open("config", NVS_READWRITE, &handle) != ESP_OK) return;
    nvs_erase_key(handle, "pending"); nvs_commit(handle); nvs_close(handle);
}

static httpd_handle_t provisioning_server;

enum {
    BOOT_BUTTON_PIN = 0,
    BOOT_HOLD_MS = 3000,
    PORTAL_TIMEOUT_MS = 10 * 60 * 1000,
};

// The portal is entered through a restart so that it always starts from a clean Wi-Fi driver.
static void restart_into_portal(void) {
    nvs_handle_t handle;
    if (nvs_open("config", NVS_READWRITE, &handle) == ESP_OK) {
        nvs_set_u8(handle, "portal", 1);
        nvs_commit(handle);
        nvs_close(handle);
    }
    esp_restart();
}

static bool take_portal_request(void) {
    nvs_handle_t handle;
    if (nvs_open("config", NVS_READWRITE, &handle) != ESP_OK) return false;
    uint8_t requested = 0;
    if (nvs_get_u8(handle, "portal", &requested) == ESP_OK) {
        nvs_erase_key(handle, "portal");
        nvs_commit(handle);
    }
    nvs_close(handle);
    return requested != 0;
}

static void boot_button_task(void *argument) {
    (void)argument;
    const gpio_config_t button = {
        .pin_bit_mask = 1ULL << BOOT_BUTTON_PIN,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&button));
    int held_ms = 0;
    for (;;) {
        held_ms = gpio_get_level(BOOT_BUTTON_PIN) == 0 ? held_ms + 100 : 0;
        if (held_ms >= BOOT_HOLD_MS) {
            ESP_LOGI(TAG, "Przycisk BOOT: pusc, aby otworzyc portal konfiguracji");
            while (gpio_get_level(BOOT_BUTTON_PIN) == 0) vTaskDelay(pdMS_TO_TICKS(100));
            restart_into_portal();
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}

static esp_err_t provisioning_page(httpd_req_t *request) {
    const char *html = "<!doctype html><html><meta charset='utf-8'><title>ESP32 provisioning</title>"
        "<h1>ESP32 konfiguracja</h1><form method='post' action='/save'>"
        "Wi-Fi SSID <input name='wifi_ssid' required maxlength='32'><br>"
        "Haslo Wi-Fi <input name='wifi_pass' type='password' maxlength='64'><br>"
        "MQTT host <input name='mqtt_host' required maxlength='127'><br>"
        "MQTT port <input name='mqtt_port' value='8883' type='number'><br>"
        "MQTT user <input name='mqtt_user' maxlength='63'><br>"
        "MQTT haslo <input name='mqtt_pass' type='password' maxlength='63'><br>"
        "<button>Zapisz i uruchom</button></form></html>";
    return httpd_resp_send(request, html, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t provisioning_save(httpd_req_t *request) {
    // Static: only the single HTTP server task runs this handler. Encoded values may be 3x longer.
    static char body[1536];
    if (request->content_len == 0 || request->content_len >= sizeof(body)) {
        httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Niepoprawny rozmiar formularza");
        return ESP_OK;
    }
    size_t total = 0;
    while (total < request->content_len) {
        int received = httpd_req_recv(request, body + total, request->content_len - total);
        if (received <= 0) return ESP_FAIL;
        total += (size_t)received;
    }
    body[total] = '\0';
    char ssid[33] = {0}, wifi_pass[65] = {0}, host[128] = {0};
    char user[64] = {0}, pass[64] = {0}, port_text[8] = {0};
    if (!form_value(body, "wifi_ssid", ssid, sizeof(ssid))
        || !form_value(body, "wifi_pass", wifi_pass, sizeof(wifi_pass))
        || !form_value(body, "mqtt_host", host, sizeof(host))
        || !form_value(body, "mqtt_port", port_text, sizeof(port_text))
        || !form_value(body, "mqtt_user", user, sizeof(user))
        || !form_value(body, "mqtt_pass", pass, sizeof(pass))) {
        httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Brak pola albo za dluga wartosc");
        return ESP_OK;
    }
    char *end = NULL;
    long port = strtol(port_text, &end, 10);
    if (!ssid[0] || !host[0] || *end != '\0' || port < 1 || port > 65535) {
        httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Niepoprawna konfiguracja");
        return ESP_OK;
    }
    if (save_pending_config(ssid, wifi_pass, host, (int)port, user, pass) != ESP_OK) {
        httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR, "Blad zapisu NVS");
        return ESP_OK;
    }
    httpd_resp_sendstr(request, "Zapisano. Urzadzenie uruchomi sie ponownie.");
    vTaskDelay(pdMS_TO_TICKS(500));
    esp_restart();
    return ESP_OK;
}

static void start_provisioning_portal(void) {
    wifi_config_t ap = {0};
    snprintf((char *)ap.ap.ssid, sizeof(ap.ap.ssid), "ESP32-Agent-%.19s", device_id);
    ap.ap.ssid_len = strlen((char *)ap.ap.ssid);
    ap.ap.authmode = WIFI_AUTH_OPEN;
#ifdef PROVISIONING_AP_PASSWORD
    _Static_assert(sizeof(PROVISIONING_AP_PASSWORD) >= 9 && sizeof(PROVISIONING_AP_PASSWORD) <= 64,
                   "PROVISIONING_AP_PASSWORD: 8-63 znaki");
    memcpy(ap.ap.password, PROVISIONING_AP_PASSWORD, sizeof(PROVISIONING_AP_PASSWORD));
    ap.ap.authmode = WIFI_AUTH_WPA2_PSK;
#endif
    ap.ap.max_connection = 2;
    ESP_ERROR_CHECK(esp_netif_create_default_wifi_ap() ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_AP));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP, &ap));
    ESP_ERROR_CHECK(esp_wifi_start());
    httpd_config_t config = HTTPD_DEFAULT_CONFIG();
    ESP_ERROR_CHECK(httpd_start(&provisioning_server, &config));
    httpd_uri_t root = {.uri = "/", .method = HTTP_GET, .handler = provisioning_page};
    httpd_uri_t save = {.uri = "/save", .method = HTTP_POST, .handler = provisioning_save};
    ESP_ERROR_CHECK(httpd_register_uri_handler(provisioning_server, &root));
    ESP_ERROR_CHECK(httpd_register_uri_handler(provisioning_server, &save));
    ESP_LOGI(TAG, "Provisioning: polacz sie z AP %s i otworz http://192.168.4.1", ap.ap.ssid);
}

static void usb_reply(const char *json) {
    printf("\n@res %s\n", json);
    fflush(stdout);
}

static void usb_info(void) {
    cJSON *info = cJSON_CreateObject();
    if (!info) return;
    cJSON_AddBoolToObject(info, "success", true);
    cJSON_AddStringToObject(info, "type", "info");
    cJSON_AddStringToObject(info, "device_id", device_id);
    cJSON_AddNumberToObject(info, "protocol_version", 2);
    cJSON_AddBoolToObject(info, "configured", device_config.wifi_ssid[0] != '\0');
    cJSON_AddBoolToObject(info, "wifi_connected",
                          (xEventGroupGetBits(network_events) & WIFI_CONNECTED) != 0);
    cJSON_AddBoolToObject(info, "mqtt_connected", mqtt_connected);
    cJSON_AddBoolToObject(info, "pending", device_config.pending);
    char *text = cJSON_PrintUnformatted(info);
    cJSON_Delete(info);
    if (!text) return;
    usb_reply(text);
    cJSON_free(text);
}

static void usb_line(const char *line, size_t length) {
    static Message message;
    if (!strcmp(line, "@info")) {
        usb_info();
    } else if (!strncmp(line, "@cmd ", 5) && length - 5 <= MAX_PAYLOAD) {
        message.length = length - 5;
        message.from_usb = true;
        memcpy(message.data, line + 5, message.length + 1);
        char *response = NULL;
        xQueueSend(commands, &message, portMAX_DELAY);
        xQueueReceive(usb_responses, &response, portMAX_DELAY);
        if (response) {
            usb_reply(response);
            cJSON_free(response);
        } else {
            usb_reply("{\"success\":false,\"error\":\"invalid command\"}");
        }
    } else if (!strncmp(line, "@config ", 8)) {
        static DeviceConfig next;
        if (!parse_device_config(line + 8, &next)
            || save_pending_config(next.wifi_ssid, next.wifi_password, next.mqtt_host,
                                   next.mqtt_port, next.mqtt_user, next.mqtt_pass) != ESP_OK) {
            usb_reply("{\"success\":false,\"type\":\"config\",\"error\":\"invalid configuration\"}");
            return;
        }
        usb_reply("{\"success\":true,\"type\":\"config\"}");
        vTaskDelay(pdMS_TO_TICKS(500));
        esp_restart();
    }
}

// Line protocol on the programming port; other lines in either direction are ordinary logs.
static void usb_task(void *argument) {
    (void)argument;
    static char line[MAX_PAYLOAD + 16];
    size_t length = 0;
    bool overflow = false;
    for (;;) {
        char c;
        if (uart_read_bytes(UART_NUM_0, &c, 1, portMAX_DELAY) != 1) continue;
        if (c == '\n' || c == '\r') {
            line[length] = '\0';
            if (length && !overflow) usb_line(line, length);
            length = 0;
            overflow = false;
        } else if (length + 1 < sizeof(line)) {
            line[length++] = c;
        } else {
            overflow = true;
        }
    }
}

static void set_device_identity(void) {
#ifdef ESP32_DEVICE_ID
    snprintf(device_id, sizeof(device_id), "%s", ESP32_DEVICE_ID);
#else
    uint8_t mac[6];
    ESP_ERROR_CHECK(esp_read_mac(mac, ESP_MAC_WIFI_STA));
    snprintf(device_id, sizeof(device_id), "esp32-%02x%02x%02x", mac[3], mac[4], mac[5]);
#endif
    snprintf(command_topic, sizeof(command_topic), "devices/%s/commands", device_id);
    snprintf(response_topic, sizeof(response_topic), "devices/%s/responses", device_id);
    snprintf(heartbeat_topic, sizeof(heartbeat_topic), "devices/%s/heartbeat", device_id);
}

void app_main(void) {
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);
    load_device_config();
    set_device_identity();
    commands = xQueueCreate(3, sizeof(Message));
    responses = xQueueCreate(8, sizeof(char *));
    network_events = xEventGroupCreate();
    usb_responses = xQueueCreate(1, sizeof(char *));
    ESP_ERROR_CHECK(commands && responses && usb_responses && network_events
                    ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(uart_driver_install(UART_NUM_0, 2048, 0, 0, NULL, 0));
    ESP_ERROR_CHECK(xTaskCreate(usb_task, "usb", 6144, NULL, 4, NULL) == pdPASS
                    ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(xTaskCreate(hardware_task, "hardware", 16384, NULL, 5, NULL) == pdPASS
                    ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    ESP_ERROR_CHECK(esp_netif_create_default_wifi_sta() ? ESP_OK : ESP_ERR_NO_MEM);
    bool portal_requested = take_portal_request();
    ESP_ERROR_CHECK(xTaskCreate(boot_button_task, "boot-button", 3072, NULL, 2, NULL) == pdPASS
                    ? ESP_OK : ESP_ERR_NO_MEM);
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    bool unconfigured = !device_config.wifi_ssid[0]
        || !strcmp(device_config.wifi_ssid, "TWOJA_SIEC_WIFI");
    if (unconfigured || portal_requested) {
        start_provisioning_portal();
        if (!unconfigured) {
            // Nobody saved a new configuration: go back to the stored one.
            vTaskDelay(pdMS_TO_TICKS(PORTAL_TIMEOUT_MS));
            esp_restart();
        }
        return;
    }
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event, NULL));
    wifi_config_t wifi = {0};
    size_t ssid_length = strlen(device_config.wifi_ssid);
    size_t password_length = strlen(device_config.wifi_password);
    if (ssid_length > sizeof(wifi.sta.ssid) || password_length > sizeof(wifi.sta.password)) {
        ESP_LOGE(TAG, "Za dlugi SSID lub haslo Wi-Fi w include/secrets.h");
        return;
    }
    memcpy(wifi.sta.ssid, device_config.wifi_ssid, ssid_length);
    memcpy(wifi.sta.password, device_config.wifi_password, password_length);
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    EventBits_t connected = xEventGroupWaitBits(network_events, WIFI_CONNECTED, pdFALSE, pdTRUE,
                                                 pdMS_TO_TICKS(30000));
    if (!(connected & WIFI_CONNECTED)) {
        if (device_config.pending) {
            // The restored configuration gets its own attempt before the portal opens.
            rollback_pending_config();
            esp_restart();
        }
#ifdef PROVISIONING_AP_PASSWORD
        restart_into_portal();
#else
        // Never expose an open portal on a configured device because Wi-Fi dropped:
        // without a password only the BOOT button opens it. Keep retrying instead of
        // restarting, so that programs and USB control keep working meanwhile.
        xEventGroupWaitBits(network_events, WIFI_CONNECTED, pdFALSE, pdTRUE, portMAX_DELAY);
#endif
    }

    esp_sntp_config_t sntp = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
    ESP_ERROR_CHECK(esp_netif_sntp_init(&sntp));
    int ntp_attempts = 0;
    while (time(NULL) < 1700000000 && ntp_attempts++ < 120) vTaskDelay(pdMS_TO_TICKS(500));
    if (time(NULL) < 1700000000 && device_config.pending) {
        rollback_pending_config();
        esp_restart();
    }
    ESP_LOGI(TAG, "Czas zsynchronizowany, uruchamiam MQTT TLS");

    esp_mqtt_client_config_t config = {0};
    config.broker.address.hostname = device_config.mqtt_host;
    config.broker.address.port = device_config.mqtt_port;
    config.broker.address.transport = MQTT_TRANSPORT_OVER_SSL;
#ifdef UNIVERSAL_BUILD
    config.broker.verification.crt_bundle_attach = esp_crt_bundle_attach;
#else
    config.broker.verification.certificate = ROOT_CA;
#endif
    config.credentials.client_id = device_id;
    config.credentials.username = device_config.mqtt_user;
    config.credentials.authentication.password = device_config.mqtt_pass;
    config.network.reconnect_timeout_ms = 5000;
    config.buffer.size = 1024;
    esp_mqtt_client_handle_t client = esp_mqtt_client_init(&config);
    ESP_ERROR_CHECK(client ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(esp_mqtt_client_register_event(client, MQTT_EVENT_ANY, mqtt_event, NULL));
    ESP_ERROR_CHECK(xTaskCreate(publisher_task, "responses", 4096, client, 4, NULL) == pdPASS
                    ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(xTaskCreate(heartbeat_task, "heartbeat", 3072, client, 3, NULL) == pdPASS
                    ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(esp_mqtt_client_start(client));
    if (device_config.pending) {
        int attempts = 0;
        while (!mqtt_connected && attempts++ < 40) vTaskDelay(pdMS_TO_TICKS(500));
        if (!mqtt_connected) {
            rollback_pending_config();
            esp_restart();
        }
        confirm_pending_config();
    }
}
#endif
