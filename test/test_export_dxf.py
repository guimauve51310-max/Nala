"""Vérifie hors machine les coordonnées exportées après transformation d'un DXF."""
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ezdxf
from PySide6.QtWidgets import QApplication, QDialog

from src.core.dxf_loader import Entite
from src.ui.mise_en_page import MiseEnPageWidget


class TestExportDXF(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_chemin_principal_actualise_avec_chemin_secondaire(self):
        points = [(1, 2), (3, 4)]
        secondaire = [(2, 3), (2, 4)]
        entite = Entite("TEST", points, sous_chemins=[points, secondaire])
        entite.points = [(10, 20), (30, 40)]
        self.assertEqual(entite.tous_les_chemins(), [entite.points, secondaire])

    def test_export_apres_redimensionnement_et_positionnement(self):
        with tempfile.TemporaryDirectory() as dossier:
            dxf = Path(dossier) / "rectangle.dxf"
            sortie = Path(dossier) / "rectangle.nc"
            doc = ezdxf.new(units=ezdxf.units.MM)
            doc.modelspace().add_lwpolyline(
                [(10, 20), (30, 20), (30, 30), (10, 30)], close=True
            )
            doc.saveas(dxf)

            mise_en_page = MiseEnPageWidget()
            self.addCleanup(mise_en_page.close)
            with patch("src.ui.mise_en_page.QFileDialog.getOpenFileName",
                       return_value=(str(dxf), "")):
                mise_en_page.charger_dxf()

            item, = mise_en_page.items_entites
            item.setSelected(True)
            mise_en_page.check_verrou.setChecked(False)
            mise_en_page.spin_largeur_cible.setValue(60)
            mise_en_page.spin_hauteur_cible.setValue(25)
            mise_en_page.appliquer_redimensionnement()
            mise_en_page.spin_pos_x.setValue(73.25)
            mise_en_page.spin_pos_y.setValue(42.5)
            mise_en_page.appliquer_positionnement()

            sx, sy = (mise_en_page.sens_axes()[axe] for axe in ("ex", "ey"))
            path = item.path()
            affiches = {(path.elementAt(i).x * sx, path.elementAt(i).y * sy)
                        for i in range(path.elementCount())}
            self.assertEqual(affiches, {
                (73.25, 42.5), (133.25, 42.5),
                (133.25, 67.5), (73.25, 67.5),
            })

            masque, = mise_en_page.masques
            masque.puissance_line = masque.puissance_fill = 20
            masque.espacement_fill = 5
            for mode in ("line", "fill"):
                with self.subTest(mode=mode):
                    masque.mode_rendu = mode
                    with (
                        patch("src.ui.mise_en_page.QDialog.exec",
                              return_value=QDialog.Accepted),
                        patch("src.ui.mise_en_page.QFileDialog.getSaveFileName",
                              return_value=(str(sortie), "")),
                        patch("src.ui.mise_en_page.QMessageBox.information"),
                    ):
                        mise_en_page.generer_gcode_action()

                    gcode = sortie.read_text(encoding="utf-8")
                    self.assertRegex(gcode, r"(?m)^G21\b")
                    self.assertRegex(gcode, r"(?m)^G90\b")
                    # Les déplacements de retour portent un commentaire.
                    coordonnees = {(float(x), float(y)) for x, y in re.findall(
                        r"(?m)^G[01] X(-?[\d.]+) Y(-?[\d.]+)(?: F\d+)?$", gcode
                    )}
                    if mode == "line":
                        self.assertEqual(coordonnees, affiches)
                    else:
                        self.assertEqual(coordonnees, {
                            (x, y) for x in (73.25, 133.25)
                            for y in (45, 50, 55, 60, 65)
                        })
