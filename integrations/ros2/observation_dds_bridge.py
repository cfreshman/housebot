"""Optional robotics metadata adapter using native ROS2 lifecycle and DDS QoS.

Accept the existing Housebot observation dictionaries unchanged; no acquisition,
camera/audio data, timestamp estimation, extra archive, or alternate world store.
The caller supplies explicit stream-to-topic mappings. Run only when a ROS client
actually requests this interface; existing FFmpeg/LiveKit transport remains separate.
"""
import json
from rclpy.lifecycle import LifecycleNode
from rclpy.qos import QoSProfile,HistoryPolicy,ReliabilityPolicy,DurabilityPolicy
from std_msgs.msg import String

def live_observation_qos():
    return QoSProfile(history=HistoryPolicy.KEEP_LAST,depth=1,
                      reliability=ReliabilityPolicy.BEST_EFFORT,durability=DurabilityPolicy.VOLATILE)

def current_status_qos():
    # State snapshot only, not guaranteed event log. New listeners receive the
    # latest state while writer exists, instead of replaying arbitrary history.
    return QoSProfile(history=HistoryPolicy.KEEP_LAST,depth=1,
                      reliability=ReliabilityPolicy.RELIABLE,durability=DurabilityPolicy.TRANSIENT_LOCAL)

class ObservationDDSBridge(LifecycleNode):
    def __init__(self, stream_topics, status_topic, **kwargs):
        super().__init__('housebot_observation_bridge',**kwargs)
        self.stream_topics=dict(stream_topics)
        self.status_topic=status_topic
        self.live_publishers={}
        self.status_publisher=None

    def on_configure(self,state):
        self.live_publishers={
            key:self.create_lifecycle_publisher(String,topic,live_observation_qos())
            for key,topic in self.stream_topics.items()
        }
        self.status_publisher=self.create_lifecycle_publisher(String,self.status_topic,current_status_qos())
        return super().on_configure(state)

    def on_cleanup(self,state):
        for publisher in self.live_publishers.values():
            self.destroy_lifecycle_publisher(publisher)
        self.live_publishers.clear()
        if self.status_publisher is not None:
            self.destroy_lifecycle_publisher(self.status_publisher)
            self.status_publisher=None
        return super().on_cleanup(state)

    def publish_observation(self,observation):
        # The normalized envelope is directly serialized without changing its
        # identity, captureTime, source clock, or coordinate frame.
        key=(observation['sensorId'],observation['streamId'])
        publisher=self.live_publishers[key]
        publisher.publish(String(data=json.dumps(observation,separators=(',',':'),ensure_ascii=False)))

    def publish_status(self,snapshot):
        self.status_publisher.publish(String(data=json.dumps(snapshot,separators=(',',':'),ensure_ascii=False)))
