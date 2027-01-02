// SPDX-License-Identifier: MIT
// Edit Surface in the main window (app/COMMANDS.md "Edit Surface and
// Refit Surface"): the face's control net drawn and picked over the view
// while the panel is open, by the overlay that draws a Form's cage
// (view/FormCageOverlay.hpp). A click on a control point sets the panel's
// hidden picks, a drag its hidden drag; the panel reads the net again and
// has it drawn (commands/SurfacePoleCommands.cpp).
#include "MainWindow.hpp"

#include <optional>
#include <utility>

#include <QtLogging>

#include "OcctViewer.hpp"
#include "commands/Commands.hpp"
#include "commands/FormCage.hpp"
#include "framework/CommandRegistry.hpp"
#include "view/FormCageOverlay.hpp"

namespace mitcad {

void MainWindow::registerSurfacePoleActions() {
  SurfacePoleHooks hooks;
  // Where the face is seen: in the occurrence it was picked in, else in the
  // first one of its body's component; the root's as it is.
  hooks.placement = [this](const SelectionItem& face) -> std::optional<gp_Trsf> {
    QString occurrence = face.occurrence;
    if (occurrence.isEmpty()) {
      const auto body = m_snapshot.bodies.constFind(face.owner);
      occurrence = body != m_snapshot.bodies.constEnd() ? m_snapshot.firstOccurrence(body->component) : QString();
    }
    if (occurrence.isEmpty()) {
      return std::nullopt;
    }
    return placementOf(occurrence).Transformation();
  };
  const auto placement = hooks.placement;
  hooks.show = [this, placement](const SelectionItem& face, const forms::Cage& net, const QString& picked) {
    if (!m_poleOverlay) {
      m_poleOverlay = new FormCageOverlay(*m_viewer);
      const auto pass = [this](const char* input) {
        return [this, input](const QString& value) {
          if (!chooseInCommand(QString::fromLatin1(kEditSurfaceCommand), QString::fromLatin1(input), value)) {
            qDebug().noquote() << QStringLiteral("Control point %1 not taken: Edit Surface is not open")
                                      .arg(QString::fromLatin1(input));
          }
        };
      };
      connect(m_poleOverlay, &FormCageOverlay::pickRequested, this, pass("picked"));
      connect(m_poleOverlay, &FormCageOverlay::dragRequested, this, pass("drag"));
    }
    const std::optional<gp_Trsf> at = placement(face);
    m_poleOverlay->setCage(net, at ? *at : gp_Trsf());
    m_poleOverlay->setPicked(forms::pickedOf(picked), forms::Kind::Vertices, true, false);
  };
  hooks.ended = [this] {
    if (m_poleOverlay) {
      m_poleOverlay->hide();
      m_poleOverlay->deleteLater();
    }
    m_poleOverlay = nullptr;
  };
  registerSurfacePoleCommands(*m_registry, *this, *this, hooks);
}

} // namespace mitcad
