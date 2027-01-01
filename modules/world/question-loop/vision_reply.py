"""Agent-facing admission outcomes. Never probe or change the scheduler."""
import sys

# Only known service outcomes may reach a tool reply. Exception text can
# include paths or implementation details and never crosses the boundary.
_REASONS={
 'constrained VL headroom unavailable':('capacity-check','The on-demand vision provider did not obtain fresh capacity and ownership confirmation.'),
 'constrained VL post-load reserve unavailable':('post-load-capacity','The provider could not confirm its reserve after loading.'),
 'constrained VL reserve violated':('reserve','The provider reported insufficient free device memory during startup.'),
 'constrained VL owner changed':('provider-changed','The provider changed while the request was waiting.'),
 'constrained VL exited':('startup-exit','The on-demand provider exited during startup.'),
 'constrained VL startup timeout':('startup-timeout','The on-demand provider did not start in time.'),
 'vision transition still in progress':('switch-pending','A model transition was still pending.'),
 'vision recovery still in progress':('recovery-pending','The visual provider was still recovering.'),
 'requested vision variant unavailable; retained decision service':('variant-unavailable','The requested description model could not be made available. The decision path was retained.'),
 'vision switch not ready; no silent fallback':('switch-timeout','The provider was not ready before the switch deadline.'),
 'model explicitly paused':('paused','The provider is paused.'),
 'native model request queue busy':('queue-busy','The model request queue remained busy.'),
 'native model startup unavailable':('startup','The requested model could not start.'),
 'native model unavailable':('unavailable','The requested model is unavailable.'),
 'fresh host memory unavailable':('host-capacity','Fresh host memory was unavailable.'),
 'GPU lease remains busy':('lease-busy','Another operation still holds the device lease.'),
 'independent vision switching unavailable':('switch-unavailable','This provider cannot switch to the requested model.'),
 'vision supervisor changed during transition':('provider-changed','The provider changed during the transition.'),
 'vision supervisor exited during transition':('provider-exit','The provider exited during the transition.'),
 'shared native group unavailable':('group-unavailable','The local inference service is unavailable.'),
 'shared decision group unavailable; do not switch':('decision-unavailable','The prerequisite decision service was unavailable.')
}

def admission_failure(diagnostics,error=None):
    stage=diagnostics.get('stage')
    if stage not in ('residency','clip-residency'):return None
    if stage=='clip-residency' and 'leaseAndSwitchMs' in diagnostics:return None
    if stage=='residency' and diagnostics.get('leaseAndSwitchMs')is not None:return None
    # Existing service adapters call here from inside their exception handler.
    # Capture the active exception while the original failure is available.
    if error is None:error=sys.exc_info()[1]
    key=str(error) if type(error) is RuntimeError else None
    category,message=_REASONS.get(key,('unspecified','The visual description provider was not acquired.'))
    return dict(status='unavailable',code='local-vision-admission-unavailable',
        stage=stage,newInterpretation=False,admissionReason=category,
        note=message+' This gives no evidence about what is in the scene.',
        nextEvidence='There is no promised retry time. Use earlier observations or a direct typed question on a camera where available. A fresh provider or capacity change can justify trying the description again.')
