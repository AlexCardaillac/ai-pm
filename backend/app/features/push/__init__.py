"""Push feature: Web Push subscriptions, the VAPID sender and the test push.

The core pipeline (app.core.notifications) decides what to send and emits
`notification.ready`; this feature's subscriber sends it to every subscribed browser.
"""

from app.core.features import Feature
from app.core.notifications import READY_EVENT
from app.features.push.api import router
from app.features.push.service import on_notification_ready

feature = Feature(name="push", router=router, subscribers={READY_EVENT: (on_notification_ready,)})
