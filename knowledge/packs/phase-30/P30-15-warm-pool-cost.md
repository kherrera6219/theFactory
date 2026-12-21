# P30-15 · Quantify the cost of prewarmed compute capacity

**Suggested agent IDs** 04, 49, 48

**Deliverable** Warm pool readiness and cost scorecard

## Quick guidance

Compare EC2 warm pool readiness and cost per correct job with cold launches. Include excess demand, idle costs and replenishment between bursts.

## Quality scorecard

The service owner sets a readiness target and cost ceiling before testing. Measure from demand arrival to the first correct response from added capacity. Exclude responses from existing instances from this timing measure. Include standby storage, initialization, replenishment and running charges across the complete observation period.

## Worked example

Use identical Linux images and four-vCPU instances in one test region. Replay ten bursts of 1,000 synthetic jobs over a day with cold starts, then repeat with two stopped instances in a warm pool. Each burst requests four additional instances. Track the two overflow launches separately. Verify outputs against expected totals and deduplicate retries by job ID.

## Acceptance check

For an illustrative 45-second readiness goal in nine of ten bursts and a $0.01 cost ceiling per accepted job, divide total spend by distinct correct completions. Require all 10,000 jobs to finish within their deadlines. Reject a pool that hides slow overflow behind one fast response.

## Reference

[AWS • EC2 Auto Scaling warm pools](https://docs.aws.amazon.com/autoscaling/ec2/userguide/ec2-auto-scaling-warm-pools.html)
