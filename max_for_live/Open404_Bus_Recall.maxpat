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
      610.0,
      405.0
    ],
    "openinpresentation": 1,
    "devicewidth": 490.0,
    "description": "Open404_Bus_Recall - Open404-Live Max for Live Device",
    "boxes": [
      {
        "box": {
          "id": "obj_thisdev",
          "maxclass": "live.thisdevice",
          "numinlets": 1,
          "numoutlets": 3,
          "outlettype": [
            "bang",
            "int",
            "int"
          ],
          "patching_rect": [
            20.0,
            20.0,
            100.0,
            22.0
          ]
        }
      },
      {
        "box": {
          "id": "obj_tab",
          "maxclass": "live.tab",
          "numinlets": 1,
          "numoutlets": 3,
          "outlettype": [
            "",
            "",
            "float"
          ],
          "patching_rect": [
            20.0,
            60.0,
            280.0,
            24.0
          ],
          "presentation": 1,
          "presentation_rect": [
            12.0,
            10.0,
            290.0,
            24.0
          ],
          "parameter_enable": 1,
          "varname": "BusSelectTab",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "FX Bus Select",
              "parameter_shortname": "Bus",
              "parameter_type": 2,
              "parameter_enum": [
                "BUS 1",
                "BUS 2",
                "BUS 3",
                "BUS 4",
                "INPUT FX"
              ],
              "parameter_initial_enable": 1,
              "parameter_initial": [
                0
              ]
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_ch_add",
          "maxclass": "newobj",
          "numinlets": 2,
          "numoutlets": 1,
          "outlettype": [
            "int"
          ],
          "patching_rect": [
            20.0,
            100.0,
            36.0,
            22.0
          ],
          "text": "+ 1"
        }
      },
      {
        "box": {
          "id": "obj_mfx_menu",
          "maxclass": "live.menu",
          "numinlets": 1,
          "numoutlets": 3,
          "outlettype": [
            "",
            "",
            "float"
          ],
          "patching_rect": [
            140.0,
            100.0,
            180.0,
            20.0
          ],
          "presentation": 1,
          "presentation_rect": [
            12.0,
            44.0,
            165.0,
            20.0
          ],
          "parameter_enable": 1,
          "varname": "MFXSelect",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Bus 1-4 MFX Select (CC 83)",
              "parameter_shortname": "MFX",
              "parameter_type": 2,
              "parameter_enum": [
                "Bypass",
                "Filter+Drive",
                "Resonator",
                "Sync Delay",
                "TimeCtrlDly",
                "Cassette Sim",
                "Lo-fi",
                "303 VinylSim",
                "404 VinylSim",
                "Chorus",
                "JUNO Chorus",
                "Flanger",
                "Phaser",
                "Wah",
                "Slicer",
                "Tremolo/Pan",
                "Chromatic PS",
                "Hyper-Reso",
                "Ring Mod",
                "Crusher",
                "Overdrive",
                "Distortion",
                "Equalizer",
                "Compressor",
                "Reverb",
                "SX Reverb",
                "SX Delay",
                "Cloud Delay",
                "Tape Echo",
                "Super Filter",
                "WrmSaturator",
                "Scatter",
                "Downer",
                "Ha-Dou",
                "Ko-Da-Ma",
                "Zan-Zou",
                "To-Gu-Ro",
                "Stopper"
              ],
              "parameter_initial_enable": 1,
              "parameter_initial": [
                0
              ]
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_ifx_menu",
          "maxclass": "live.menu",
          "numinlets": 1,
          "numoutlets": 3,
          "outlettype": [
            "",
            "",
            "float"
          ],
          "patching_rect": [
            340.0,
            100.0,
            180.0,
            20.0
          ],
          "presentation": 1,
          "presentation_rect": [
            185.0,
            44.0,
            155.0,
            20.0
          ],
          "parameter_enable": 1,
          "varname": "InputFXSelect",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Input FX Select (Ch5 CC 83)",
              "parameter_shortname": "InputFX",
              "parameter_type": 2,
              "parameter_enum": [
                "Bypass",
                "Auto Pitch",
                "Vocoder",
                "Harmony",
                "Gt Amp Sim",
                "Chorus",
                "JUNO Chorus",
                "Reverb",
                "TimeCtrlDly",
                "Chromatic PS",
                "Downer",
                "WrmSaturator",
                "303 VinylSim",
                "404 VinylSim",
                "Cassette Sim",
                "Lo-fi",
                "Equalizer",
                "Compressor"
              ],
              "parameter_initial_enable": 1,
              "parameter_initial": [
                0
              ]
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_grab",
          "maxclass": "live.text",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "",
            ""
          ],
          "patching_rect": [
            340.0,
            60.0,
            90.0,
            22.0
          ],
          "presentation": 1,
          "presentation_rect": [
            312.0,
            10.0,
            90.0,
            24.0
          ],
          "parameter_enable": 1,
          "text": "EFX Grab",
          "texton": "GRAB ON",
          "varname": "EFXGrabToggle",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "EFX Grab Cache (CC 19)",
              "parameter_shortname": "Grab",
              "parameter_type": 2,
              "parameter_enum": [
                "Off",
                "On"
              ]
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_grab_scale",
          "maxclass": "newobj",
          "numinlets": 2,
          "numoutlets": 1,
          "outlettype": [
            "int"
          ],
          "patching_rect": [
            340.0,
            130.0,
            44.0,
            22.0
          ],
          "text": "* 127"
        }
      },
      {
        "box": {
          "id": "obj_midiin",
          "maxclass": "newobj",
          "numinlets": 1,
          "numoutlets": 1,
          "outlettype": [
            "int"
          ],
          "patching_rect": [
            460.0,
            20.0,
            50.0,
            22.0
          ],
          "text": "midiin"
        }
      },
      {
        "box": {
          "id": "obj_midiout",
          "maxclass": "newobj",
          "numinlets": 1,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            460.0,
            290.0,
            55.0,
            22.0
          ],
          "text": "midiout"
        }
      },
      {
        "box": {
          "id": "obj_ctl_sel",
          "maxclass": "newobj",
          "numinlets": 3,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            140.0,
            290.0,
            75.0,
            22.0
          ],
          "text": "ctlout 83 1"
        }
      },
      {
        "box": {
          "id": "obj_ctl_grab",
          "maxclass": "newobj",
          "numinlets": 3,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            340.0,
            290.0,
            75.0,
            22.0
          ],
          "text": "ctlout 19 1"
        }
      },
      {
        "box": {
          "id": "obj_ctrl_1",
          "maxclass": "live.dial",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "",
            "float"
          ],
          "patching_rect": [
            12.0,
            256.0,
            48.0,
            48.0
          ],
          "presentation": 1,
          "presentation_rect": [
            12.0,
            76.0,
            48.0,
            48.0
          ],
          "parameter_enable": 1,
          "varname": "CTRL1",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Page 1 Knob 1 (CC 16)",
              "parameter_shortname": "CTRL1",
              "parameter_type": 1,
              "parameter_mmin": 0.0,
              "parameter_mmax": 127.0,
              "parameter_initial_enable": 1,
              "parameter_initial": [
                64.0
              ],
              "parameter_unitstyle": 0
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_ctl_1",
          "maxclass": "newobj",
          "numinlets": 3,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            12.0,
            260.0,
            62.0,
            22.0
          ],
          "text": "ctlout 16 1"
        }
      },
      {
        "box": {
          "id": "obj_ctrl_2",
          "maxclass": "live.dial",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "",
            "float"
          ],
          "patching_rect": [
            68.0,
            256.0,
            48.0,
            48.0
          ],
          "presentation": 1,
          "presentation_rect": [
            68.0,
            76.0,
            48.0,
            48.0
          ],
          "parameter_enable": 1,
          "varname": "CTRL2",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Page 1 Knob 2 (CC 17)",
              "parameter_shortname": "CTRL2",
              "parameter_type": 1,
              "parameter_mmin": 0.0,
              "parameter_mmax": 127.0,
              "parameter_initial_enable": 1,
              "parameter_initial": [
                64.0
              ],
              "parameter_unitstyle": 0
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_ctl_2",
          "maxclass": "newobj",
          "numinlets": 3,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            68.0,
            260.0,
            62.0,
            22.0
          ],
          "text": "ctlout 17 1"
        }
      },
      {
        "box": {
          "id": "obj_ctrl_3",
          "maxclass": "live.dial",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "",
            "float"
          ],
          "patching_rect": [
            124.0,
            256.0,
            48.0,
            48.0
          ],
          "presentation": 1,
          "presentation_rect": [
            124.0,
            76.0,
            48.0,
            48.0
          ],
          "parameter_enable": 1,
          "varname": "CTRL3",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Page 1 Knob 3 (CC 18)",
              "parameter_shortname": "CTRL3",
              "parameter_type": 1,
              "parameter_mmin": 0.0,
              "parameter_mmax": 127.0,
              "parameter_initial_enable": 1,
              "parameter_initial": [
                64.0
              ],
              "parameter_unitstyle": 0
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_ctl_3",
          "maxclass": "newobj",
          "numinlets": 3,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            124.0,
            260.0,
            62.0,
            22.0
          ],
          "text": "ctlout 18 1"
        }
      },
      {
        "box": {
          "id": "obj_ctrl_4",
          "maxclass": "live.dial",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "",
            "float"
          ],
          "patching_rect": [
            180.0,
            256.0,
            48.0,
            48.0
          ],
          "presentation": 1,
          "presentation_rect": [
            180.0,
            76.0,
            48.0,
            48.0
          ],
          "parameter_enable": 1,
          "varname": "CTRL4",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Page 2 Knob 1 (CC 80)",
              "parameter_shortname": "CTRL4",
              "parameter_type": 1,
              "parameter_mmin": 0.0,
              "parameter_mmax": 127.0,
              "parameter_initial_enable": 1,
              "parameter_initial": [
                64.0
              ],
              "parameter_unitstyle": 0
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_ctl_4",
          "maxclass": "newobj",
          "numinlets": 3,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            180.0,
            260.0,
            62.0,
            22.0
          ],
          "text": "ctlout 80 1"
        }
      },
      {
        "box": {
          "id": "obj_ctrl_5",
          "maxclass": "live.dial",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "",
            "float"
          ],
          "patching_rect": [
            236.0,
            256.0,
            48.0,
            48.0
          ],
          "presentation": 1,
          "presentation_rect": [
            236.0,
            76.0,
            48.0,
            48.0
          ],
          "parameter_enable": 1,
          "varname": "CTRL5",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Page 2 Knob 2 (CC 81)",
              "parameter_shortname": "CTRL5",
              "parameter_type": 1,
              "parameter_mmin": 0.0,
              "parameter_mmax": 127.0,
              "parameter_initial_enable": 1,
              "parameter_initial": [
                64.0
              ],
              "parameter_unitstyle": 0
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_ctl_5",
          "maxclass": "newobj",
          "numinlets": 3,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            236.0,
            260.0,
            62.0,
            22.0
          ],
          "text": "ctlout 81 1"
        }
      },
      {
        "box": {
          "id": "obj_ctrl_6",
          "maxclass": "live.dial",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "",
            "float"
          ],
          "patching_rect": [
            292.0,
            256.0,
            48.0,
            48.0
          ],
          "presentation": 1,
          "presentation_rect": [
            292.0,
            76.0,
            48.0,
            48.0
          ],
          "parameter_enable": 1,
          "varname": "CTRL6",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Page 2 Knob 3 (CC 82)",
              "parameter_shortname": "CTRL6",
              "parameter_type": 1,
              "parameter_mmin": 0.0,
              "parameter_mmax": 127.0,
              "parameter_initial_enable": 1,
              "parameter_initial": [
                64.0
              ],
              "parameter_unitstyle": 0
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_ctl_6",
          "maxclass": "newobj",
          "numinlets": 3,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            292.0,
            260.0,
            62.0,
            22.0
          ],
          "text": "ctlout 82 1"
        }
      },
      {
        "box": {
          "id": "obj_meta_comment",
          "maxclass": "comment",
          "numinlets": 1,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            12.0,
            330.0,
            480.0,
            20.0
          ],
          "text": "Fixed Wire Channels (0, 1, 2, 3, 4) (User Ch 1-5) | CC 83 Select | CC 16-18,80-82 CTRL",
          "presentation": 1,
          "presentation_rect": [
            12.0,
            134.0,
            460.0,
            20.0
          ]
        }
      }
    ],
    "lines": [
      {
        "patchline": {
          "source": [
            "obj_tab",
            0
          ],
          "destination": [
            "obj_ch_add",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ch_add",
            0
          ],
          "destination": [
            "obj_ctl_sel",
            2
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ch_add",
            0
          ],
          "destination": [
            "obj_ctl_grab",
            2
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_mfx_menu",
            0
          ],
          "destination": [
            "obj_ctl_sel",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ifx_menu",
            0
          ],
          "destination": [
            "obj_ctl_sel",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_grab",
            0
          ],
          "destination": [
            "obj_grab_scale",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_grab_scale",
            0
          ],
          "destination": [
            "obj_ctl_grab",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_midiin",
            0
          ],
          "destination": [
            "obj_midiout",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ctrl_1",
            0
          ],
          "destination": [
            "obj_ctl_1",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ch_add",
            0
          ],
          "destination": [
            "obj_ctl_1",
            2
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ctrl_2",
            0
          ],
          "destination": [
            "obj_ctl_2",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ch_add",
            0
          ],
          "destination": [
            "obj_ctl_2",
            2
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ctrl_3",
            0
          ],
          "destination": [
            "obj_ctl_3",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ch_add",
            0
          ],
          "destination": [
            "obj_ctl_3",
            2
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ctrl_4",
            0
          ],
          "destination": [
            "obj_ctl_4",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ch_add",
            0
          ],
          "destination": [
            "obj_ctl_4",
            2
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ctrl_5",
            0
          ],
          "destination": [
            "obj_ctl_5",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ch_add",
            0
          ],
          "destination": [
            "obj_ctl_5",
            2
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ctrl_6",
            0
          ],
          "destination": [
            "obj_ctl_6",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ch_add",
            0
          ],
          "destination": [
            "obj_ctl_6",
            2
          ]
        }
      }
    ]
  }
}
