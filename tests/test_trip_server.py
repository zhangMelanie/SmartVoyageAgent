import os
import unittest

from python_a2a import A2AClient


@unittest.skipUnless(os.getenv("RUN_INTEGRATION_TESTS") == "1",
                     "需要先启动对应 A2A 服务；设置 RUN_INTEGRATION_TESTS=1 后运行")
class TestWeatherServer(unittest.TestCase):

    def test_query(self):
        client = A2AClient("http://127.0.0.1:5007")
        result = client.ask("帮我查询成都5月1号的租车信息，成都取车，成都还车")
        print(result)
        assert result