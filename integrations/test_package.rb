# Run with ruby integrations/test_package.rb (standard library only).
require 'psych'
source = File.read(File.join(__dir__, 'joyful_home.yaml'))
raise 'Missing secret references' unless source.scan(/!secret (\w+)/).flatten.sort == %w[joyful_home_authorization joyful_home_summary_url]
config = Psych.safe_load(source.gsub('!secret ', ''))
request = config.fetch('rest').fetch(0)
raise unless request['resource'] == 'joyful_home_summary_url'
raise unless request.dig('headers','Authorization') == 'joyful_home_authorization'
raise unless request['method'] == 'GET'
sensors = request.fetch('sensor')
raise unless sensors.map { |sensor| sensor['value_template'] } == ['{{ value_json.pending }}', '{{ value_json.low }}']
raise unless sensors[0]['json_attributes'] == %w[names last_check]
summary, shelf = config.fetch('automation')
raise unless summary.fetch('triggers').map { |t| t['trigger'] } == %w[time event]
raise unless shelf.fetch('initial_state') == false
raise unless shelf['actions'].last.fetch('event') == summary['triggers'].last.fetch('event_type')
raise unless summary['actions'][2]['choose'].length == 2
puts 'PASS: read-only GET, sensors, secrets, summary, disabled shelf example'
