import unittest
from cdrivemaster.migration.junction_provider import _reject_cmd_metacharacters
class JunctionProviderTests(unittest.TestCase):
    def test_rejects_command_metacharacters(self):
        for path in ['C:\\data & more','C:\\data|x','C:\\data%TEMP%','C:\\data!x','C:\\a(b)']:
            with self.assertRaises(ValueError): _reject_cmd_metacharacters(path)
    def test_accepts_normal_unicode_and_spaces(self):
        _reject_cmd_metacharacters('D:\\CDriveMaster 数据\\Adobe Cache')
if __name__=="__main__": unittest.main()
