{
  "patcher": {
    "fileversion": 1,
    "appversion": {
      "major": 8,
      "minor": 6,
      "revision": 2,
      "architecture": "x64",
      "modernui": 1
    },
    "classnamespace": "box",
    "rect": [
      100.0,
      100.0,
      360.0,
      355.0
    ],
    "openinpresentation": 1,
    "devicewidth": 240.0,
    "description": "Open404_Audio_Insert - Open404-Live Max for Live Device",
    "boxes": [
      {
        "box": {
          "id": "obj_plugin",
          "maxclass": "newobj",
          "numinlets": 2,
          "numoutlets": 2,
          "outlettype": [
            "signal",
            "signal"
          ],
          "patching_rect": [
            20.0,
            20.0,
            60.0,
            22.0
          ],
          "text": "plugin~"
        }
      },
      {
        "box": {
          "id": "obj_plugout",
          "maxclass": "newobj",
          "numinlets": 2,
          "numoutlets": 2,
          "outlettype": [
            "signal",
            "signal"
          ],
          "patching_rect": [
            20.0,
            240.0,
            60.0,
            22.0
          ],
          "text": "plugout~"
        }
      },
      {
        "box": {
          "id": "obj_delay_l",
          "maxclass": "newobj",
          "numinlets": 2,
          "numoutlets": 1,
          "outlettype": [
            "signal"
          ],
          "patching_rect": [
            120.0,
            120.0,
            88.0,
            22.0
          ],
          "text": "delay~ 4800 0"
        }
      },
      {
        "box": {
          "id": "obj_delay_r",
          "maxclass": "newobj",
          "numinlets": 2,
          "numoutlets": 1,
          "outlettype": [
            "signal"
          ],
          "patching_rect": [
            220.0,
            120.0,
            88.0,
            22.0
          ],
          "text": "delay~ 4800 0"
        }
      },
      {
        "box": {
          "id": "obj_latency_ms",
          "maxclass": "live.numbox",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "",
            "float"
          ],
          "patching_rect": [
            120.0,
            60.0,
            72.0,
            20.0
          ],
          "presentation": 1,
          "presentation_rect": [
            12.0,
            20.0,
            76.0,
            20.0
          ],
          "parameter_enable": 1,
          "varname": "LatencyMs",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Hardware Insert Latency (ms)",
              "parameter_shortname": "Latency",
              "parameter_type": 0,
              "parameter_mmin": 0.0,
              "parameter_mmax": 100.0,
              "parameter_initial_enable": 1,
              "parameter_initial": [
                4.0
              ],
              "parameter_unitstyle": 2
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_mstosamps",
          "maxclass": "newobj",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "signal",
            "float"
          ],
          "patching_rect": [
            120.0,
            90.0,
            78.0,
            22.0
          ],
          "text": "mstosamps~"
        }
      },
      {
        "box": {
          "id": "obj_gain",
          "maxclass": "live.gain~",
          "numinlets": 2,
          "numoutlets": 5,
          "outlettype": [
            "signal",
            "signal",
            "",
            "float",
            "list"
          ],
          "patching_rect": [
            20.0,
            155.0,
            50.0,
            72.0
          ],
          "presentation": 1,
          "presentation_rect": [
            106.0,
            12.0,
            48.0,
            92.0
          ],
          "parameter_enable": 1,
          "varname": "ReturnGain",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Hardware Return Gain",
              "parameter_shortname": "Return",
              "parameter_type": 0,
              "parameter_mmin": -70.0,
              "parameter_mmax": 6.0,
              "parameter_unitstyle": 4
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_drywet",
          "maxclass": "live.dial",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "",
            "float"
          ],
          "patching_rect": [
            166.0,
            200.0,
            48.0,
            48.0
          ],
          "presentation": 1,
          "presentation_rect": [
            166.0,
            20.0,
            48.0,
            48.0
          ],
          "parameter_enable": 1,
          "varname": "DryWet",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Hardware FX Dry/Wet Mix",
              "parameter_shortname": "DryWet",
              "parameter_type": 1,
              "parameter_mmin": 0.0,
              "parameter_mmax": 100.0,
              "parameter_initial_enable": 1,
              "parameter_initial": [
                100.0
              ],
              "parameter_unitstyle": 5
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_bypass",
          "maxclass": "live.text",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "",
            ""
          ],
          "patching_rect": [
            220.0,
            60.0,
            76.0,
            22.0
          ],
          "presentation": 1,
          "presentation_rect": [
            12.0,
            56.0,
            76.0,
            22.0
          ],
          "parameter_enable": 1,
          "text": "Active",
          "texton": "Bypass",
          "varname": "InsertBypass",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Insert Bypass",
              "parameter_shortname": "Bypass",
              "parameter_type": 2,
              "parameter_enum": [
                "Active",
                "Bypass"
              ]
            }
          }
        }
      }
    ],
    "lines": [
      {
        "patchline": {
          "source": [
            "obj_plugin",
            0
          ],
          "destination": [
            "obj_delay_l",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_plugin",
            1
          ],
          "destination": [
            "obj_delay_r",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_latency_ms",
            0
          ],
          "destination": [
            "obj_mstosamps",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_mstosamps",
            1
          ],
          "destination": [
            "obj_delay_l",
            1
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_mstosamps",
            1
          ],
          "destination": [
            "obj_delay_r",
            1
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_delay_l",
            0
          ],
          "destination": [
            "obj_gain",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_delay_r",
            0
          ],
          "destination": [
            "obj_gain",
            1
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_gain",
            0
          ],
          "destination": [
            "obj_plugout",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_gain",
            1
          ],
          "destination": [
            "obj_plugout",
            1
          ]
        }
      }
    ]
  }
}
