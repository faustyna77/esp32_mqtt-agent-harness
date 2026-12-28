#pragma once

// Bez tej linii identyfikator powstaje z adresu MAC, np. esp32-a1b2c3.
#define ESP32_DEVICE_ID "esp32-001"

// Haslo sieci portalu konfiguracji (8-63 znaki). Bez niego siec jest otwarta,
// a portal nie otwiera sie sam po utracie Wi-Fi (tylko przycisk BOOT).
// #define PROVISIONING_AP_PASSWORD "zmien-to-haslo"

// Dane sieci Wi-Fi
static const char WIFI_SSID[] = "TWOJA_SIEC_WIFI";
static const char WIFI_PASSWORD[] = "TWOJE_HASLO_WIFI";

// Dane brokera EMQX Cloud
static const char MQTT_HOST[] = "TWOJ_HOST.emqxsl.com";
static const int MQTT_PORT = 8883;

static const char MQTT_USER[] = "esp32-device";
static const char MQTT_PASS[] = "TWOJE_HASLO_MQTT";

// Certyfikat CA EMQX
static const char ROOT_CA[] =
    "-----BEGIN CERTIFICATE-----\n"
    "TUTAJ_WKLEJ_ZAWARTOSC_CERTYFIKATU\n"
    "-----END CERTIFICATE-----\n";
