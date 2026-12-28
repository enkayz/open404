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
      460.0,
      355.0
    ],
    "openinpresentation": 1,
    "devicewidth": 340.0,
    "description": "Open404_Pattern_Launcher - Open404-Live Max for Live Device",
    "boxes": [
      {
        "box": {
          "id": "obj_bank",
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
            40.0,
            260.0,
            24.0
          ],
          "presentation": 1,
          "presentation_rect": [
            12.0,
            12.0,
            280.0,
            24.0
          ],
          "parameter_enable": 1,
          "varname": "PatternBank",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Pattern Bank (A-J)",
              "parameter_shortname": "Bank",
              "parameter_type": 2,
              "parameter_enum": [
                "A",
                "B",
                "C",
                "D",
                "E",
                "F",
                "G",
                "H",
                "I",
                "J"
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
          "id": "obj_ptn",
          "maxclass": "live.menu",
          "numinlets": 1,
          "numoutlets": 3,
          "outlettype": [
            "",
            "",
            "float"
          ],
          "patching_rect": [
            20.0,
            80.0,
            120.0,
            22.0
          ],
          "presentation": 1,
          "presentation_rect": [
            12.0,
            46.0,
            110.0,
            22.0
          ],
          "parameter_enable": 1,
          "varname": "PatternIndex",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Pattern Number (1-16)",
              "parameter_shortname": "Pattern",
              "parameter_type": 2,
              "parameter_enum": [
                "PTN 01",
                "PTN 02",
                "PTN 03",
                "PTN 04",
                "PTN 05",
                "PTN 06",
                "PTN 07",
                "PTN 08",
                "PTN 09",
                "PTN 10",
                "PTN 11",
                "PTN 12",
                "PTN 13",
                "PTN 14",
                "PTN 15",
                "PTN 16"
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
          "id": "obj_mode_toggle",
          "maxclass": "live.text",
          "numinlets": 1,
          "numoutlets": 2,
          "outlettype": [
            "",
            ""
          ],
          "patching_rect": [
            160.0,
            80.0,
            110.0,
            22.0
          ],
          "presentation": 1,
          "presentation_rect": [
            132.0,
            46.0,
            110.0,
            22.0
          ],
          "parameter_enable": 1,
          "text": "Send PC",
          "texton": "Send Note",
          "varname": "LaunchProtocol",
          "saved_attribute_attributes": {
            "valueof": {
              "parameter_longname": "Launch Protocol (PC vs Note)",
              "parameter_shortname": "Mode",
              "parameter_type": 2,
              "parameter_enum": [
                "ProgramChange",
                "NoteTrigger"
              ]
            }
          }
        }
      },
      {
        "box": {
          "id": "obj_fire",
          "maxclass": "live.button",
          "numinlets": 1,
          "numoutlets": 1,
          "outlettype": [
            ""
          ],
          "patching_rect": [
            290.0,
            40.0,
            32.0,
            32.0
          ],
          "presentation": 1,
          "presentation_rect": [
            256.0,
            42.0,
            32.0,
            32.0
          ],
          "parameter_enable": 1,
          "varname": "FirePattern"
        }
      },
      {
        "box": {
          "id": "obj_bank_mul",
          "maxclass": "newobj",
          "numinlets": 2,
          "numoutlets": 1,
          "outlettype": [
            "int"
          ],
          "patching_rect": [
            20.0,
            130.0,
            40.0,
            22.0
          ],
          "text": "* 16"
        }
      },
      {
        "box": {
          "id": "obj_sum",
          "maxclass": "newobj",
          "numinlets": 2,
          "numoutlets": 1,
          "outlettype": [
            "int"
          ],
          "patching_rect": [
            20.0,
            165.0,
            40.0,
            22.0
          ],
          "text": "+ 0"
        }
      },
      {
        "box": {
          "id": "obj_pgmout",
          "maxclass": "newobj",
          "numinlets": 2,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            20.0,
            210.0,
            62.0,
            22.0
          ],
          "text": "pgmout 1"
        }
      },
      {
        "box": {
          "id": "obj_makenote",
          "maxclass": "newobj",
          "numinlets": 3,
          "numoutlets": 2,
          "outlettype": [
            "float",
            "float"
          ],
          "patching_rect": [
            120.0,
            210.0,
            110.0,
            22.0
          ],
          "text": "makenote 100 120"
        }
      },
      {
        "box": {
          "id": "obj_noteout",
          "maxclass": "newobj",
          "numinlets": 3,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            120.0,
            248.0,
            68.0,
            22.0
          ],
          "text": "noteout 1"
        }
      },
      {
        "box": {
          "id": "obj_comment",
          "maxclass": "comment",
          "numinlets": 1,
          "numoutlets": 0,
          "outlettype": [],
          "patching_rect": [
            12.0,
            285.0,
            380.0,
            20.0
          ],
          "text": "Dummy-clip Bank A-J / Pattern 1-16 Program Change & Note launcher",
          "presentation": 1,
          "presentation_rect": [
            12.0,
            82.0,
            310.0,
            20.0
          ]
        }
      }
    ],
    "lines": [
      {
        "patchline": {
          "source": [
            "obj_bank",
            0
          ],
          "destination": [
            "obj_bank_mul",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_bank_mul",
            0
          ],
          "destination": [
            "obj_sum",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_ptn",
            0
          ],
          "destination": [
            "obj_sum",
            1
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_sum",
            0
          ],
          "destination": [
            "obj_pgmout",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_sum",
            0
          ],
          "destination": [
            "obj_makenote",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_fire",
            0
          ],
          "destination": [
            "obj_sum",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_makenote",
            0
          ],
          "destination": [
            "obj_noteout",
            0
          ]
        }
      },
      {
        "patchline": {
          "source": [
            "obj_makenote",
            1
          ],
          "destination": [
            "obj_noteout",
            1
          ]
        }
      }
    ]
  }
}
